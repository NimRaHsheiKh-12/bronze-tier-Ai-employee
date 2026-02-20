"""
Gmail Watcher using OAuth2 and Gmail API
Modern, secure alternative to IMAP + App Password
"""

import os
import sys
import time
import json
import logging
from pathlib import Path
from datetime import datetime
import re
from base64 import urlsafe_b64decode

# Gmail API dependencies
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('gmail_watcher_oauth.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

# OAuth2 scopes
SCOPES = ['https://www.googleapis.com/gmail.readonly']


class GmailWatcherOAuth2:
    """Secure Gmail watcher using OAuth2 authentication"""
    
    CHECK_INTERVAL = 30  # seconds
    
    def __init__(self, token_path="token.json", credentials_path="credentials.json"):
        self.token_path = Path(token_path)
        self.credentials_path = Path(credentials_path)
        
        # Vault paths
        self.base_dir = Path(__file__).parent
        self.capture_folder = self.base_dir / "Capture"
        self.capture_folder.mkdir(exist_ok=True)
        
        # Gmail service
        self.service = None
        self.creds = None
        
    def authenticate(self) -> bool:
        """Authenticate using OAuth2 flow"""
        # Load existing token
        if self.token_path.exists():
            self.creds = Credentials.from_authorized_user_file(
                self.token_path, SCOPES
            )
        
        # Refresh or re-authenticate
        if not self.creds or not self.creds.valid:
            if self.creds and self.creds.expired and self.creds.refresh_token:
                logger.info("Refreshing expired token...")
                try:
                    self.creds.refresh(Request())
                    self._save_token()
                    logger.info("Token refreshed successfully")
                except Exception as e:
                    logger.warning(f"Token refresh failed: {e}")
                    self.creds = None
            
            if not self.creds or not self.creds.valid:
                if not self.credentials_path.exists():
                    logger.error("OAuth2 credentials file not found!")
                    logger.error("Download from: https://console.cloud.google.com/apis/credentials")
                    logger.error("Create OAuth2 Client ID > Desktop app > Download JSON as 'credentials.json'")
                    return False
                
                logger.info("Starting OAuth2 authorization flow...")
                logger.info("A browser window will open. Sign in and grant permission.")
                
                try:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        self.credentials_path, SCOPES
                    )
                    self.creds = flow.run_local_server(port=0)
                    self._save_token()
                    logger.info("Authentication successful!")
                except Exception as e:
                    logger.error(f"OAuth2 flow failed: {e}")
                    return False
        
        # Build Gmail API service
        try:
            self.service = build('gmail', 'v1', credentials=self.creds)
            # Test connection
            profile = self.service.users().getProfile(userId='me').execute()
            logger.info(f"Connected to: {profile['emailAddress']}")
            return True
        except Exception as e:
            logger.error(f"Failed to build Gmail service: {e}")
            return False
    
    def _save_token(self):
        """Save OAuth2 token to file"""
        with open(self.token_path, 'w', encoding='utf-8') as f:
            f.write(self.creds.to_json())
        logger.debug("Token saved")
    
    def _decode_mime_words(self, text: str) -> str:
        """Decode MIME encoded header text"""
        if not text:
            return ""
        from email.header import decode_header
        decoded = decode_header(text)
        result = []
        for fragment, encoding in decoded:
            if isinstance(fragment, bytes):
                result.append(fragment.decode(encoding or 'utf-8', errors='ignore'))
            else:
                result.append(str(fragment))
        return ''.join(result)
    
    def _get_email_body(self, message: dict) -> str:
        """Extract plain text body from Gmail API message"""
        body = ""
        parts = message.get('payload', {}).get('parts', [])
        
        # Try to find plain text part
        for part in parts:
            if part.get('mimeType') == 'text/plain':
                data = part.get('body', {}).get('data', '')
                if data:
                    body = urlsafe_b64decode(data).decode('utf-8', errors='ignore')
                    break
        
        # Fallback: check nested parts
        if not body and parts:
            for part in parts:
                sub_parts = part.get('parts', [])
                for sub_part in sub_parts:
                    if sub_part.get('mimeType') == 'text/plain':
                        data = sub_part.get('body', {}).get('data', '')
                        if data:
                            body = urlsafe_b64decode(data).decode('utf-8', errors='ignore')
                            break
        
        # Fallback: check body directly (for non-multipart)
        if not body:
            data = message.get('payload', {}).get('body', {}).get('data', '')
            if data:
                body = urlsafe_b64decode(data).decode('utf-8', errors='ignore')
        
        return body.strip()
    
    def _sanitize_filename(self, name: str) -> str:
        """Remove invalid characters from filename"""
        invalid_chars = r'[<>:"/\\|?*]'
        sanitized = re.sub(invalid_chars, '_', name)
        return sanitized[:50]
    
    def _save_email_as_markdown(self, subject: str, sender: str, 
                                  body: str, received_date: str) -> Path:
        """Save email as markdown file in Capture folder"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_subject = self._sanitize_filename(subject) or "No_Subject"
        filename = f"{timestamp}_{safe_subject}.md"
        filepath = self.capture_folder / filename
        
        body_escaped = body.replace('|', '\\|')
        sender_escaped = sender.replace('|', '\\|')
        subject_escaped = subject.replace('|', '\\|')
        
        markdown = f"""# {subject_escaped}

| Metadata | Value |
|----------|-------|
| **From** | {sender_escaped} |
| **Received** | {received_date} |
| **Saved** | {datetime.now().isoformat()} |
| **Status** | Inbox |

---

## Content

{body_escaped}
"""
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(markdown)
            logger.info(f"Saved: {filepath.name}")
            return filepath
        except Exception as e:
            logger.error(f"Failed to save email: {e}")
            return None
    
    def process_unread_emails(self) -> int:
        """Fetch and process unread emails via Gmail API"""
        try:
            # Search for unread messages
            results = self.service.users().messages().list(
                userId='me',
                q='is:unread',
                maxResults=50
            ).execute()
            
            messages = results.get('messages', [])
            if not messages:
                return 0
            
            logger.info(f"Found {len(messages)} unread email(s)")
            processed = 0
            
            for msg in messages:
                try:
                    # Get full message
                    message = self.service.users().messages().get(
                        userId='me',
                        id=msg['id'],
                        format='full'
                    ).execute()
                    
                    # Extract headers
                    headers = message.get('payload', {}).get('headers', {})
                    subject = next((h['value'] for h in headers if h['name'] == 'Subject'), 'No Subject')
                    sender = next((h['value'] for h in headers if h['name'] == 'From'), 'Unknown')
                    received_date = next((h['value'] for h in headers if h['name'] == 'Date'), '')
                    
                    subject = self._decode_mime_words(subject)
                    sender = self._decode_mime_words(sender)
                    
                    # Extract body
                    body = self._get_email_body(message)
                    
                    # Save to Capture folder
                    filepath = self._save_email_as_markdown(subject, sender, body, received_date)
                    
                    if filepath:
                        # Mark as read
                        self.service.users().messages().modify(
                            userId='me',
                            id=msg['id'],
                            body={'removeLabelIds': ['UNREAD']}
                        ).execute()
                        processed += 1
                        logger.info(f"Processed: {subject[:60]}...")
                    
                except Exception as e:
                    logger.error(f"Error processing message {msg['id']}: {e}")
                    continue
            
            return processed
            
        except HttpError as e:
            logger.error(f"Gmail API error: {e}")
            return 0
        except Exception as e:
            logger.error(f"Error in process_unread_emails: {e}")
            return 0
    
    def run(self):
        """Main watcher loop"""
        logger.info("=" * 50)
        logger.info("Gmail Watcher (OAuth2) Starting...")
        logger.info("=" * 50)
        
        if not self.authenticate():
            logger.error("Authentication failed. Cannot start watcher.")
            return
        
        try:
            while True:
                processed = self.process_unread_emails()
                
                if processed > 0:
                    logger.info(f"Batch complete: {processed} email(s) saved to Capture/")
                
                time.sleep(self.CHECK_INTERVAL)
                
        except KeyboardInterrupt:
            logger.info("Watcher stopped by user")
        except Exception as e:
            logger.error(f"Fatal error: {e}")


def main():
    watcher = GmailWatcherOAuth2()
    watcher.run()


if __name__ == "__main__":
    main()
