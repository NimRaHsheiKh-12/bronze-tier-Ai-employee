# Gmail Watcher Setup Instructions

## Prerequisites

1. Python 3.6+
2. No additional packages required (uses built-in libraries)

## Setting up Gmail Access with App Password

### Step 1: Enable 2-Factor Authentication

1. Go to your [Google Account settings](https://myaccount.google.com/)
2. Navigate to Security
3. Under "Signing in to Google," select 2-Step Verification
4. Follow the prompts to enable 2FA

### Step 2: Generate an App Password

1. In your Google Account settings, go to Security
2. Under "Signing in to Google," select App passwords
3. Select "Mail" as the app and "Other" as the device (give it a name like "Gmail Watcher")
4. Click "Generate"
5. Copy the 16-character password that appears

### Step 3: Update gmail_credentials.json

Update the `gmail_credentials.json` file with:

- `email`: Your Gmail address
- `password`: The 16-character app password you just generated

## Running the Watcher

1. Ensure all required files are in place:
   - `watcher_gmail.py`
   - `gmail_credentials.json`
   - `skills.py` (with `process_inbox()` and `update_dashboard()` functions)

2. Run the watcher:
   ```bash
   python watcher_gmail.py
   ```

## Important Notes

- The script will continuously monitor your Gmail inbox for new emails
- New emails will be saved as markdown files in the `Capture` folder
- The script calls `process_inbox()` and `update_dashboard()` functions from `skills.py` after processing emails
- Use Ctrl+C to stop the script
- Check `gmail_watcher.log` for detailed logs of all operations