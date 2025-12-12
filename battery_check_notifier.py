import os
import time
import json
import logging
import argparse
import boto3
import psycopg2
import firebase_admin
from firebase_admin import credentials, messaging
from datetime import datetime, timedelta
from dateutil import parser
from dotenv import load_dotenv

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('battery_check.log')
    ]
)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

def initialize_firebase():
    """Initialize Firebase Admin SDK with credentials"""
    cred_path = os.getenv('FIREBASE_CREDENTIALS_PATH')
    if not cred_path or not os.path.exists(cred_path):
        raise FileNotFoundError(f"Firebase credentials not found at {cred_path}")
        
    try:
        cred = credentials.Certificate(cred_path)
        firebase_admin.initialize_app(cred)
        logger.info("✅ Firebase initialized successfully")
    except ValueError as e:
        if "already exists" in str(e):
            logger.debug("Firebase already initialized")
        else:
            logger.error(f"Firebase initialization error: {e}")
            raise

def get_old_battery_locks():
    """Fetch locks with battery checks older than 30 days from DynamoDB"""
    dynamodb = boto3.resource(
        'dynamodb',
        region_name=os.getenv('AWS_REGION'),
        aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
        aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
    )
    
    table = dynamodb.Table('locks')
    one_month_ago = (datetime.utcnow() - timedelta(days=30)).isoformat()
    
    try:
        response = table.scan(
            FilterExpression='last_checked <= :one_month_ago',
            ExpressionAttributeValues={':one_month_ago': one_month_ago}
        )
        return response.get('Items', [])
    except Exception as e:
        print(f"Error fetching from DynamoDB: {e}")
        return []

def get_user_fcm_tokens(lock_ids):
    """Get FCM tokens for users associated with given lock IDs"""
    if not lock_ids:
        return []
    
    try:
        conn = psycopg2.connect(
            dbname=os.getenv('DB_NAME'),
            user=os.getenv('DB_USER'),
            password=os.getenv('DB_PASSWORD'),
            host=os.getenv('DB_HOST')
        )
        cur = conn.cursor()
        
        query = """
        SELECT fcm_id, lock_id, user_id 
        FROM lock_user_mapping 
        WHERE lock_id = ANY(%s)
        """
        cur.execute(query, (lock_ids,))
        results = cur.fetchall()
        return [{'fcm_id': row[0], 'lock_id': row[1], 'user_id': row[2]} for row in results]
        
    except Exception as e:
        print(f"Database error: {e}")
        return []
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

def send_fcm_notification(fcm_token, lock_id, user_id, test_mode=False):
    """
    Send FCM notification and track the event
    
    Args:
        fcm_token (str): The FCM token of the recipient
        lock_id (str): The ID of the lock
        user_id (str): The ID of the user
        test_mode (bool): If True, simulate sending (for testing)
        
    Returns:
        bool: True if notification was sent successfully, False otherwise
    """
    notification_id = f"batt_check_{lock_id}_{user_id}_{int(datetime.utcnow().timestamp())}"
    
    if not fcm_token or len(fcm_token) < 10:  # Basic validation
        logger.warning(f"Invalid FCM token for user {user_id}")
        return False
    
    try:
        if test_mode:
            logger.info(f"[TEST] Would send notification to user {user_id} for lock {lock_id}")
            return True
            
        message = messaging.Message(
            notification=messaging.Notification(
                title='🔋 Battery Check Needed',
                body=f'Your lock {lock_id} needs a battery check! Tap to update.',
            ),
            token=fcm_token,
            data={
                'type': 'battery_check',
                'lock_id': lock_id,
                'user_id': str(user_id),
                'notification_id': notification_id,
                'timestamp': datetime.utcnow().isoformat(),
                'click_action': 'FLUTTER_NOTIFICATION_CLICK'
            },
            apns=messaging.APNSConfig(
                headers={
                    'apns-priority': '10',  # High priority for time-sensitive notifications
                    'apns-push-type': 'background',
                    'apns-topic': 'com.yourapp.bundleid'  # Replace with your app's bundle ID
                }
            )
        )
        
        response = messaging.send(message)
        track_notification(lock_id, user_id, notification_id, 'sent')
        logger.info(f"✅ Notification sent to user {user_id} for lock {lock_id}")
        return True
        
    except messaging.UnregisteredError as e:
        logger.warning(f"Unregistered FCM token for user {user_id}: {e}")
        track_notification(lock_id, user_id, notification_id, 'failed', str(e))
        return False
    except Exception as e:
        logger.error(f"❌ Failed to send to user {user_id}: {e}", exc_info=True)
        track_notification(lock_id, user_id, notification_id, 'failed', str(e))
        return False

def track_notification(lock_id, user_id, notification_id, status, error_msg=None):
    """
    Track notification status in the database
    
    Args:
        lock_id (str): The ID of the lock
        user_id (str): The ID of the user
        notification_id (str): Unique ID for this notification
        status (str): Status of the notification (sent/failed/clicked)
        error_msg (str, optional): Error message if status is 'failed'
    """
    conn = None
    cur = None
    
    try:
        conn = psycopg2.connect(
            dbname=os.getenv('DB_NAME'),
            user=os.getenv('DB_USER'),
            password=os.getenv('DB_PASSWORD'),
            host=os.getenv('DB_HOST'),
            connect_timeout=10
        )
        conn.autocommit = False
        cur = conn.cursor()
        
        # Create table if not exists
        cur.execute("""
        CREATE TABLE IF NOT EXISTS notification_logs (
            id SERIAL PRIMARY KEY,
            notification_id VARCHAR(255) NOT NULL,
            lock_id VARCHAR(100) NOT NULL,
            user_id VARCHAR(100) NOT NULL,
            status VARCHAR(50) NOT NULL,
            error_message TEXT,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(notification_id, status)
        )
        """)
        
        # Insert or update the notification status
        cur.execute("""
        INSERT INTO notification_logs 
        (notification_id, lock_id, user_id, status, error_message, updated_at)
        VALUES (%s, %s, %s, %s, %s, NOW())
        ON CONFLICT (notification_id, status) 
        DO UPDATE SET 
            updated_at = EXCLUDED.updated_at,
            error_message = EXCLUDED.error_message
        RETURNING id
        """, (notification_id, lock_id, user_id, status, error_msg))
        
        conn.commit()
        logger.debug(f"Tracked notification: {notification_id} - {status}")
        
    except Exception as e:
        logger.error(f"Error tracking notification: {e}", exc_info=True)
        if conn:
            conn.rollback()
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description='Send battery check notifications')
    parser.add_argument('--schedule', action='store_true',
                      help='Run in scheduled mode (weekly)')
    parser.add_argument('--test', action='store_true',
                      help='Run in test mode (no actual notifications sent)')
    return parser.parse_args()

def get_next_run_time():
    """Calculate next run time (next week same time)"""
    return datetime.now() + timedelta(weeks=1)

def wait_until_next_run():
    """Wait until next scheduled run time"""
    next_run = get_next_run_time()
    logger.info(f"⏰ Next run scheduled for: {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
    time_until_next = (next_run - datetime.now()).total_seconds()
    if time_until_next > 0:
        time.sleep(time_until_next)

def send_notifications():
    """Core notification sending logic"""
    logger.info("🔍 Checking for locks with outdated battery levels...")
    old_locks = get_old_battery_locks()
    
    if not old_locks:
        logger.info("✅ No locks found with outdated battery checks")
        return 0, 0
    
    lock_ids = [lock['lock_id'] for lock in old_locks]
    logger.info(f"🔑 Found {len(lock_ids)} locks needing attention")
    
    user_tokens = get_user_fcm_tokens(lock_ids)
    if not user_tokens:
        logger.warning("⚠️ No users found to notify")
        return 0, 0
    
    logger.info(f"👥 Found {len(user_tokens)} users to notify")
    success_count = 0
    
    for user in user_tokens:
        if send_fcm_notification(user['fcm_id'], user['lock_id'], user['user_id']):
            success_count += 1
    
    return success_count, len(user_tokens)

def main():
    args = parse_arguments()
    
    # Initialize services
    try:
        initialize_firebase()
    except Exception as e:
        logger.error(f"❌ Failed to initialize services: {e}")
        if not args.schedule:
            raise
        time.sleep(300)  # Wait 5 minutes before retrying
        main()
        return
    
    while True:
        try:
            logger.info("\n" + "="*50)
            logger.info(f"🚀 Starting notification batch at {datetime.now()}")
            logger.info("="*50)
            
            success_count, total_count = send_notifications()
            
            logger.info("\n📊 Notification Summary:")
            logger.info(f"   Total notifications sent: {success_count}/{total_count}")
            logger.info(f"   Failed notifications: {total_count - success_count}")
            logger.info("✅ Notification process completed")
            
            if not args.schedule:
                break
                
            logger.info("\n" + "="*50)
            logger.info("Batch completed. Scheduling next run...")
            wait_until_next_run()
            
        except KeyboardInterrupt:
            logger.info("\n👋 Script stopped by user")
            break
        except Exception as e:
            logger.error(f"\n❌ Error in main execution: {e}", exc_info=True)
            if not args.schedule:
                raise
            logger.info("Will retry in 1 hour...")
            time.sleep(3600)  # Wait 1 hour before retrying

if __name__ == "__main__":
    main()
