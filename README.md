# Battery Check Notification System

A Python script that sends FCM notifications to users who haven't checked their lock's battery level in the last month. The system is designed to run weekly and includes features for tracking notification delivery and user engagement.

## Features

### 1. **Scheduled Notifications**
   - **Description**: Automatically sends notifications to users with outdated battery checks
   - **Code**: `main()` function with `--schedule` flag
   - **Implementation**: Uses a while loop with timed delays for weekly execution

### 2. **Firebase Cloud Messaging**
   - **Description**: Sends push notifications to mobile devices
   - **Code**: `send_fcm_notification()` function
   - **Implementation**: Uses Firebase Admin SDK to deliver notifications with custom payload

### 3. **Database Integration**
   - **Description**: Connects to DynamoDB and PostgreSQL
   - **Code**: `get_old_battery_locks()` and `get_user_fcm_tokens()`
   - **Implementation**: 
     - DynamoDB: Queries for locks with outdated battery checks
     - PostgreSQL: Retrieves user FCM tokens and logs notification status

### 4. **Notification Tracking**
   - **Description**: Tracks notification delivery and failures
   - **Code**: `track_notification()` function
   - **Implementation**: Logs all notification events with timestamps and status

### 5. **Error Handling & Logging**
   - **Description**: Comprehensive error handling and logging
   - **Code**: Logging configuration and try-except blocks
   - **Implementation**: Logs to both console and file with timestamps

## Prerequisites

- Python 3.7+
- Firebase project with FCM enabled
- AWS account with DynamoDB access
- PostgreSQL database
- Required Python packages (see `requirements.txt`)

## Setup

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd battery-check-notifier
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up environment variables**
   Create a `.env` file in the project root:
   ```bash
   # Database
   DB_NAME=your_db
   DB_USER=your_user
   DB_PASSWORD=your_password
   DB_HOST=your-rds-endpoint.rds.amazonaws.com

   # AWS
   AWS_REGION=your-region
   AWS_ACCESS_KEY_ID=your-access-key
   AWS_SECRET_ACCESS_KEY=your-secret-key

   # Firebase
   FIREBASE_CREDENTIALS_PATH=path/to/your/firebase-credentials.json
   ```

4. **Set up Firebase**
   - Download your Firebase Admin SDK private key
   - Place it in your project directory
   - Update `FIREBASE_CREDENTIALS_PATH` in `.env`

5. **Database Setup**
   Run this SQL to create the required table:
   ```sql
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
   );
   ```

## Usage

### Run Once
```bash
python battery_check_notifier.py
```

### Run in Scheduled Mode (Weekly)
```bash
python battery_check_notifier.py --schedule
```

### Test Mode (Dry Run)
```bash
python battery_check_notifier.py --test
```

## Command Line Arguments

| Argument    | Description                                      | Default |
|-------------|--------------------------------------------------|---------|
| `--schedule`| Run in scheduled mode (weekly)                   | False   |
| `--test`    | Run in test mode (no actual notifications sent)  | False   |

## Logs

Logs are stored in `battery_check.log` in the project directory with the following format:
```
2023-12-12 17:30:45,123 - INFO - 🔍 Checking for locks with outdated battery levels...
2023-12-12 17:30:46,234 - INFO - 🔑 Found 5 locks needing attention
```

## Monitoring

Check the notification logs in your PostgreSQL database:
```sql
SELECT * FROM notification_logs 
WHERE created_at > NOW() - INTERVAL '7 days'
ORDER BY created_at DESC;
```

## License

[Your License Here]
