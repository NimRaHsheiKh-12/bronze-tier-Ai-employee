"""
Secure Gmail IMAP Watcher using App Password
For hackathon automation - saves emails to Capture folder as .md files
"""

import os
import sys
import time
import imaplib
import email
from email.header import decode_header
import json
from datetime import datetime
import logging
from pathlib import Path
import importlib.util
import re

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('gmail_watcher.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)


class GmailWatcher:
    """Secure Gmail IMAP watcher with App Password authentication"""
    
    IMAP_SERVER = 'imap.gmail.com'
    IMAP_PORT = 993
    CHECK_INTERVAL = 30  # seconds
    
    def __init__(self, credentials_path="gmail_credentials.json"):
        self.credentials_path = credentials_path
        self.gmail_user = None
        self.gmail_app_password = None
        
        # Vault paths
        self.base_dir = Path(__file__).parent
        self.capture_folder = self.base_dir / "Capture"
        self.inbox_folder = self.base_dir / "Inbox"
        
        # Ensure folders exist
        self.capture_folder.mkdir(exist_ok=True)
        self.inbox_folder.mkdir(exist_ok=True)
        
        # Skills module
        self.skills_module = None
        self._load_skills_module()
        
        # IMAP connection
        self.mail = None
        
    def _load_skills_module(self):
        """Load skills.py module dynamically"""
        skills_path = self.base_dir / "skills.py"
        if skills_path.exists():
            try:
                spec = importlib.util.spec_from_file_location("skills", skills_path)
                self.skills_module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(self.skills_module)
                logger.info("Loaded skills.py module")
            except Exception as e:
                logger.warning(f"Could not load skills.py: {e}")
        else:
            logger.warning("skills.py not found - continuing without it")
    
    def load_credentials(self) -> bool:
        """Load Gmail credentials from JSON file"""
        try:
            with open(self.credentials_path, 'r', encoding='utf-8') as f:
                creds = json.load(f)
            
            self.gmail_user = creds.get('email', '').strip()
            self.gmail_app_password = creds.get('app_password', '').strip()
            
            # Fallback for legacy 'password' key
            if not self.gmail_app_password:
                self.gmail_app_password = creds.get('password', '').strip()
            
            if not self.gmail_user or not self.gmail_app_password:
                logger.error("Missing email or app_password in credentials file")
                return False
            
            # Validate app password format (16 chars, may have spaces)
            clean_password = self.gmail_app_password.replace(' ', '')
            if len(clean_password) != 16:
                logger.warning("App password should be 16 characters")
            
            logger.info(f"Loaded credentials for: {self.gmail_user}")
            return True
            
        except FileNotFoundError:
            logger.error(f"Credentials file not found: {self.credentials_path}")
            logger.info("Create gmail_credentials.json with: {\"email\": \"you@gmail.com\", \"app_password\": \"xxxx xxxx xxxx xxxx\"}")
            return False
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in credentials file: {e}")
            return False
        except Exception as e:
            logger.error(f"Error loading credentials: {e}")
            return False
    
    def connect(self) -> bool:
        """Establish IMAP connection to Gmail"""
        try:
            self.mail = imaplib.IMAP4_SSL(self.IMAP_SERVER, self.IMAP_PORT)
            self.mail.login(self.gmail_user, self.gmail_app_password)
            self.mail.select('INBOX')
            logger.info("Connected to Gmail IMAP")
            return True
        except imaplib.IMAP4.error as e:
            error_msg = str(e).lower()
            if 'application-specific password' in error_msg or 'app password' in error_msg:
                logger.error("Authentication failed. You need an App Password, not your regular password.")
                logger.error("Generate one at: https://myaccount.google.com/apppasswords")
            elif 'invalid credentials' in error_msg:
                logger.error("Invalid credentials. Check email and app password.")
            else:
                logger.error(f"IMAP login error: {e}")
            return False
        except Exception as e:
            logger.error(f"Connection error: {e}")
            return False
    
    def disconnect(self):
        """Close IMAP connection gracefully"""
        if self.mail:
            try:
                self.mail.close()
                self.mail.logout()
                logger.info("Disconnected from Gmail")
            except Exception:
                pass
            self.mail = None
    
    def _decode_mime_words(self, text: str) -> str:
        """Decode MIME encoded header text"""
        if not text:
            return ""
        decoded = decode_header(text)
        result = []
        for fragment, encoding in decoded:
            if isinstance(fragment, bytes):
                result.append(fragment.decode(encoding or 'utf-8', errors='ignore'))
            else:
                result.append(str(fragment))
        return ''.join(result)
    
    def _get_email_body(self, msg: email.message.Message) -> str:
        """Extract plain text body from email"""
        body = ""
        
        if msg.is_multipart():
            # Prefer plain text over HTML
            for part in msg.walk():
                content_type = part.get_content_type()
                disposition = str(part.get('Content-Disposition', ''))
                
                if content_type == 'text/plain' and 'attachment' not in disposition.lower():
                    try:
                        charset = part.get_content_charset() or 'utf-8'
                        payload = part.get_payload(decode=True)
                        if payload:
                            body = payload.decode(charset, errors='ignore')
                            break
                    except Exception:
                        continue
        else:
            if msg.get_content_type() == 'text/plain':
                try:
                    charset = msg.get_content_charset() or 'utf-8'
                    payload = msg.get_payload(decode=True)
                    if payload:
                        body = payload.decode(charset, errors='ignore')
                except Exception:
                    pass
        
        return body.strip()
    
    def _sanitize_filename(self, name: str) -> str:
        """Remove invalid characters from filename"""
        # Remove or replace invalid Windows filename characters
        invalid_chars = r'[<>:"/\\|?*]'
        sanitized = re.sub(invalid_chars, '_', name)
        return sanitized[:50]  # Limit length
    
    def _save_email_as_markdown(self, subject: str, sender: str, 
                                  body: str, received_date: str) -> Path:
        """Save email as markdown file in Capture folder"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_subject = self._sanitize_filename(subject) or "No_Subject"
        filename = f"{timestamp}_{safe_subject}.md"
        filepath = self.capture_folder / filename
        
        # Escape pipe characters in markdown table content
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
        """Fetch and process all unread emails"""
        try:
            self.mail.select('INBOX')
            status, data = self.mail.search(None, 'UNSEEN')
            
            if status != 'OK':
                logger.warning("Failed to search for unread emails")
                return 0
            
            email_ids = data[0].split()
            if not email_ids:
                return 0
            
            logger.info(f"Found {len(email_ids)} unread email(s)")
            processed = 0
            
            for email_id in email_ids:
                try:
                    status, msg_data = self.mail.fetch(email_id, '(RFC822)')
                    if status != 'OK':
                        continue
                    
                    msg = email.message_from_bytes(msg_data[0][1])
                    
                    # Extract headers
                    subject = self._decode_mime_words(msg.get('Subject', 'No Subject'))
                    sender = self._decode_mime_words(msg.get('From', 'Unknown'))
                    received_date = self._decode_mime_words(msg.get('Date', ''))
                    
                    # Extract body
                    body = self._get_email_body(msg)
                    
                    # Save to Capture folder
                    filepath = self._save_email_as_markdown(subject, sender, body, received_date)
                    
                    if filepath:
                        # Mark as read
                        self.mail.store(email_id, '+FLAGS', '\\Seen')
                        processed += 1
                        logger.info(f"Processed: {subject[:60]}...")
                    
                except Exception as e:
                    logger.error(f"Error processing email {email_id}: {e}")
                    continue
            
            return processed
            
        except Exception as e:
            logger.error(f"Error in process_unread_emails: {e}")
            return 0
    
    def _call_skills_hooks(self, emails_processed: int):
        """Call skills.py hooks after processing emails"""
        if not self.skills_module or emails_processed == 0:
            return
        
        try:
            if hasattr(self.skills_module, 'process_inbox'):
                self.skills_module.process_inbox()
                logger.debug("Called process_inbox()")
            
            if hasattr(self.skills_module, 'update_dashboard'):
                self.skills_module.update_dashboard()
                logger.debug("Called update_dashboard()")
        except Exception as e:
            logger.warning(f"Skills hook error: {e}")
    
    def run(self):
        """Main watcher loop"""
        logger.info("=" * 50)
        logger.info("Gmail Watcher Starting...")
        logger.info("=" * 50)
        
        if not self.load_credentials():
            logger.error("Cannot start without valid credentials")
            return
        
        if not self.connect():
            logger.error("Cannot start without Gmail connection")
            return
        
        try:
            while True:
                processed = self.process_unread_emails()
                
                if processed > 0:
                    self._call_skills_hooks(processed)
                    logger.info(f"Batch complete: {processed} email(s) saved to Capture/")
                
                time.sleep(self.CHECK_INTERVAL)
                
        except KeyboardInterrupt:
            logger.info("Watcher stopped by user")
        except Exception as e:
            logger.error(f"Fatal error: {e}")
        finally:
            self.disconnect()


def main():
    watcher = GmailWatcher()
    watcher.run()


if __name__ == "__main__":
    main()
