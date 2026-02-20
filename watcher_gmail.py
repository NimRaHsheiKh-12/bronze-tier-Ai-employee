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
    def __init__(self):
        # Load credentials from config file
        self.credentials_path = "gmail_credentials.json"
        self.gmail_user = None
        self.gmail_password = None  # Using app password
        
        # Vault paths
        self.capture_folder = Path("Capture")
        self.inbox_folder = Path("Inbox")
        
        # Load skills module
        self.skills_module = None
        self.load_skills_module()
        
        # Initialize IMAP connection
        self.mail = None
        self.connected = False
        
    def load_skills_module(self):
        """Load the skills module from skills.py"""
        try:
            spec = importlib.util.spec_from_file_location("skills", "skills.py")
            self.skills_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.skills_module)
            logger.info("Successfully loaded skills.py module")
        except Exception as e:
            logger.error(f"Failed to load skills.py: {e}")
            raise
    
    def load_credentials(self):
        """Load Gmail credentials from JSON file"""
        try:
            with open(self.credentials_path, 'r') as f:
                creds = json.load(f)
            
            self.gmail_user = creds.get('email')
            self.gmail_password = creds.get('password')  # Using app password
            
            if not all([self.gmail_user, self.gmail_password]):
                raise ValueError("Missing required credentials in gmail_credentials.json")
                
            logger.info(f"Loaded credentials for user: {self.gmail_user}")
            return True
            
        except FileNotFoundError:
            logger.error(f"Credentials file {self.credentials_path} not found.")
            logger.error("Please create a gmail_credentials.json file with your email and app password.")
            return False
        except json.JSONDecodeError:
            logger.error(f"Invalid JSON in {self.credentials_path}")
            return False
        except Exception as e:
            logger.error(f"Error loading credentials: {e}")
            return False
    
    def connect_to_gmail(self):
        """Connect to Gmail using IMAP with app password"""
        try:
            # Connect to Gmail IMAP server
            self.mail = imaplib.IMAP4_SSL('imap.gmail.com')
            
            # Login using email and app password
            self.mail.login(self.gmail_user, self.gmail_password)
            
            # Select inbox
            self.mail.select('inbox')
            self.connected = True
            logger.info("Successfully connected to Gmail")
            return True
            
        except Exception as e:
            logger.error(f"Failed to connect to Gmail: {e}")
            self.connected = False
            return False
    
    def refresh_connection(self):
        """Reconnect to Gmail if connection is lost"""
        try:
            # Check if connection is still alive
            status, response = self.mail.noop()
            if status != 'OK':
                logger.warning("Connection to Gmail appears to be lost, reconnecting...")
                self.mail.logout()
                return self.connect_to_gmail()
            return True
        except:
            logger.warning("Connection to Gmail appears to be lost, reconnecting...")
            try:
                self.mail.logout()
            except:
                pass  # Ignore errors when logging out
            return self.connect_to_gmail()
    
    def decode_mime_words(self, s):
        """Decode MIME encoded words in headers"""
        decoded_fragments = decode_header(s)
        fragments = []
        for fragment, encoding in decoded_fragments:
            if isinstance(fragment, bytes):
                if encoding:
                    fragment = fragment.decode(encoding)
                else:
                    fragment = fragment.decode('utf-8', errors='ignore')
            fragments.append(fragment)
        return ''.join(fragments)
    
    def get_email_body(self, msg):
        """Extract email body from message object"""
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition"))
                
                if content_type == "text/plain" and "attachment" not in content_disposition:
                    charset = part.get_content_charset()
                    try:
                        body = part.get_payload(decode=True).decode(charset or 'utf-8', errors='ignore')
                        break
                    except:
                        continue
        else:
            content_type = msg.get_content_type()
            if content_type == "text/plain":
                charset = msg.get_content_charset()
                try:
                    body = msg.get_payload(decode=True).decode(charset or 'utf-8', errors='ignore')
                except:
                    body = ""
        
        return body
    
    def save_email_as_markdown(self, subject, body, received_date):
        """Save email as markdown file in Capture folder"""
        try:
            # Generate unique filename with timestamp
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            unique_id = f"email_{timestamp_str}_{hash(subject) % 10000:04d}"
            filename = f"{unique_id}.md"
            filepath = self.capture_folder / filename
            
            # Create markdown content
            markdown_content = f"""# {subject}

**ID:** {unique_id}
**Received:** {received_date}
**Status:** Inbox
**Priority:** Medium

## Email Body

{body}
"""
            
            # Write to file
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(markdown_content)
            
            logger.info(f"Saved email to {filepath}")
            return filepath
            
        except Exception as e:
            logger.error(f"Failed to save email as markdown: {e}")
            return None
    
    def get_unread_emails(self):
        """Get list of unread email UIDs"""
        try:
            # Search for unread emails
            status, messages = self.mail.search(None, 'UNSEEN')
            if status != 'OK':
                return []
            
            # Get list of email IDs
            email_ids = messages[0].split()
            return email_ids
            
        except Exception as e:
            logger.error(f"Error getting unread emails: {e}")
            return []
    
    def process_new_emails(self):
        """Process any new unread emails"""
        try:
            email_ids = self.get_unread_emails()
            
            if not email_ids:
                return 0  # No new emails
            
            processed_count = 0
            for email_id in email_ids:
                try:
                    # Fetch the email
                    status, msg_data = self.mail.fetch(email_id, '(RFC822)')
                    
                    if status != 'OK':
                        continue
                    
                    # Parse the email
                    raw_email = msg_data[0][1]
                    msg = email.message_from_bytes(raw_email)
                    
                    # Extract subject
                    subject = self.decode_mime_words(msg.get("Subject", "No Subject"))
                    
                    # Extract body
                    body = self.get_email_body(msg)
                    
                    # Extract received date
                    received_date = msg.get("Date", datetime.now().isoformat())
                    
                    # Save as markdown file
                    filepath = self.save_email_as_markdown(subject, body, received_date)
                    
                    if filepath:
                        processed_count += 1
                        logger.info(f"Processed new email: {subject[:50]}...")
                        
                        # Mark as read to avoid processing again
                        self.mail.store(email_id, '+FLAGS', '\\Seen')
                
                except Exception as e:
                    logger.error(f"Error processing email ID {email_id}: {e}")
                    continue
            
            if processed_count > 0:
                logger.info(f"Processed {processed_count} new email(s)")
                
                # Call skills functions after processing emails
                try:
                    if hasattr(self.skills_module, 'process_inbox'):
                        self.skills_module.process_inbox()
                        logger.info("Called process_inbox() from skills.py")
                    
                    if hasattr(self.skills_module, 'update_dashboard'):
                        self.skills_module.update_dashboard()
                        logger.info("Called update_dashboard() from skills.py")
                
                except Exception as e:
                    logger.error(f"Error calling skills functions: {e}")
            
            return processed_count
            
        except Exception as e:
            logger.error(f"Error in process_new_emails: {e}")
            return 0
    
    def run(self):
        """Main loop to monitor Gmail"""
        logger.info("Starting Gmail watcher...")
        
        # Load credentials
        if not self.load_credentials():
            logger.error("Cannot proceed without valid credentials")
            return
        
        # Connect to Gmail
        if not self.connect_to_gmail():
            logger.error("Cannot proceed without connecting to Gmail")
            return
        
        try:
            while True:
                logger.debug("Checking for new emails...")
                
                # Refresh connection if needed
                if not self.refresh_connection():
                    logger.error("Could not reconnect to Gmail, stopping watcher")
                    break
                
                # Process any new emails
                new_emails_count = self.process_new_emails()
                
                # Wait before next check (avoid excessive API calls)
                time.sleep(30)  # Check every 30 seconds
                
        except KeyboardInterrupt:
            logger.info("Gmail watcher stopped by user")
        except Exception as e:
            logger.error(f"Unexpected error in main loop: {e}")
        finally:
            if self.mail:
                try:
                    self.mail.close()
                    self.mail.logout()
                except:
                    pass  # Ignore errors when closing connection
                logger.info("Disconnected from Gmail")


def main():
    """Main function to run the Gmail watcher"""
    watcher = GmailWatcher()
    watcher.run()


if __name__ == "__main__":
    main()