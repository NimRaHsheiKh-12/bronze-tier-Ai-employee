import os
import sys
import time
import imaplib
import smtplib
import email
from email.header import decode_header
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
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
    """
    Gmail automation system with IMAP reading and SMTP auto-reply support.
    
    Features:
    - Connects to Gmail using IMAP (App Password)
    - Reads UNSEEN emails and saves as markdown files
    - Sends automatic replies to qualifying emails
    - Tracks session statistics
    - Integrates with skills.py for task management
    """
    
    # Patterns to identify no-reply addresses
    NO_REPLY_PATTERNS = [
        r'^no[-_.]?reply@',
        r'^noreply@',
        r'^do[-_.]?not[-_.]?reply@',
        r'^donotreply@',
        r'^auto[-_.]?reply@',
        r'^autoreply@',
        r'^mailer[-_.]?daemon@',
        r'^mailerdaemon@',
        r'^postmaster@',
    ]
    
    # Patterns to identify OTP/verification emails (case-insensitive)
    OTP_PATTERNS = [
        r'\b(otp|one[-_.]?time[-_.]?password|verification[-_.]?code)\b',
        r'\bverify\s*(your)?\s*(account|email|identity)\b',
        r'\b(2fa|two[-_.]?factor|authentication)\s*code\b',
        r'\blogin\s*code\b',
        r'\bsecurity\s*code\b',
        r'\baccess\s*code\b',
        r'\bconfirm(ation)?\s*code\b',
        r'\byour\s*(verification|confirm(ation)?)\s*(is|code)[:\s]*\d',
    ]
    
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
        
        # SMTP connection
        self.smtp_server = None
        self.smtp_connected = False
        
        # Session tracking
        self.session_stats = {
            'emails_processed': 0,
            'replies_sent': 0,
            'start_time': None,
        }
        
        # Track replied email IDs to prevent duplicates (in-memory for session)
        self.replied_email_ids = set()
        
        # Track replied message IDs for additional duplicate prevention
        self.replied_message_ids = set()
    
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
    
    def connect_to_gmail_imap(self):
        """Connect to Gmail using IMAP with app password"""
        try:
            self.mail = imaplib.IMAP4_SSL('imap.gmail.com')
            self.mail.login(self.gmail_user, self.gmail_password)
            self.mail.select('inbox')
            self.connected = True
            logger.info("Successfully connected to Gmail IMAP")
            return True
            
        except Exception as e:
            logger.error(f"Failed to connect to Gmail IMAP: {e}")
            self.connected = False
            return False
    
    def connect_to_gmail_smtp(self):
        """Connect to Gmail using SMTP with app password (TLS, port 587)"""
        try:
            self.smtp_server = smtplib.SMTP('smtp.gmail.com', 587)
            self.smtp_server.starttls()  # Enable TLS encryption
            self.smtp_server.login(self.gmail_user, self.gmail_password)
            self.smtp_connected = True
            logger.info("Successfully connected to Gmail SMTP")
            return True
            
        except Exception as e:
            logger.error(f"Failed to connect to Gmail SMTP: {e}")
            self.smtp_connected = False
            return False
    
    def refresh_imap_connection(self):
        """Reconnect to Gmail IMAP if connection is lost"""
        try:
            status, response = self.mail.noop()
            if status != 'OK':
                logger.warning("IMAP connection appears to be lost, reconnecting...")
                self.mail.logout()
                return self.connect_to_gmail_imap()
            return True
        except Exception as e:
            logger.warning(f"IMAP connection error: {e}, reconnecting...")
            try:
                self.mail.logout()
            except:
                pass
            return self.connect_to_gmail_imap()
    
    def refresh_smtp_connection(self):
        """Reconnect to Gmail SMTP if connection is lost"""
        try:
            if self.smtp_server:
                self.smtp_server.noop()
                return True
        except:
            pass
        
        logger.warning("SMTP connection appears to be lost, reconnecting...")
        try:
            if self.smtp_server:
                self.smtp_server.quit()
        except:
            pass
        return self.connect_to_gmail_smtp()
    
    def decode_mime_words(self, s):
        """Decode MIME encoded words in headers"""
        if not s:
            return ""
        decoded_fragments = decode_header(s)
        fragments = []
        for fragment, encoding in decoded_fragments:
            if isinstance(fragment, bytes):
                if encoding:
                    try:
                        fragment = fragment.decode(encoding)
                    except (UnicodeDecodeError, LookupError):
                        fragment = fragment.decode('utf-8', errors='ignore')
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
    
    def get_email_sender(self, msg):
        """Extract sender email address from message"""
        from_header = msg.get("From", "")
        # Extract email address from format like "Name <email@example.com>"
        match = re.search(r'<([^>]+)>', from_header)
        if match:
            return match.group(1).lower()
        return from_header.lower().strip()
    
    def get_message_id(self, msg):
        """Extract Message-ID from email for duplicate tracking"""
        return msg.get("Message-ID", "")
    
    def is_no_reply_address(self, sender_email):
        """
        Check if sender is a no-reply address.
        
        Args:
            sender_email: The sender's email address
            
        Returns:
            bool: True if it's a no-reply address
        """
        for pattern in self.NO_REPLY_PATTERNS:
            if re.search(pattern, sender_email, re.IGNORECASE):
                return True
        return False
    
    def is_otp_or_verification_email(self, subject, body):
        """
        Check if email appears to be an OTP or verification code email.
        
        Args:
            subject: Email subject line
            body: Email body content
            
        Returns:
            bool: True if it's an OTP/verification email
        """
        text_to_check = f"{subject} {body}".lower()
        
        for pattern in self.OTP_PATTERNS:
            if re.search(pattern, text_to_check, re.IGNORECASE):
                return True
        return False
    
    def should_auto_reply(self, msg, sender_email, subject, body):
        """
        Determine if an email should receive an auto-reply.
        
        Args:
            msg: Email message object
            sender_email: Sender's email address
            subject: Email subject
            body: Email body
            
        Returns:
            tuple: (should_reply: bool, reason: str)
        """
        # Check if already replied in this session
        message_id = self.get_message_id(msg)
        if message_id and message_id in self.replied_message_ids:
            return False, "Already replied to this message ID"
        
        # Check for no-reply addresses
        if self.is_no_reply_address(sender_email):
            return False, f"Sender is a no-reply address: {sender_email}"
        
        # Check for OTP/verification emails
        if self.is_otp_or_verification_email(subject, body):
            return False, "Email appears to be an OTP or verification message"
        
        return True, "Eligible for auto-reply"
    
    def send_auto_reply(self, original_msg, original_subject, original_sender):
        """
        Send an automatic reply to an email.
        
        Args:
            original_msg: Original email message object
            original_subject: Original email subject
            original_sender: Original sender's email address
            
        Returns:
            bool: True if reply was sent successfully
        """
        try:
            # Ensure SMTP connection is active
            if not self.refresh_smtp_connection():
                logger.error("Cannot send reply: SMTP connection failed")
                return False
            
            # Prepare reply subject
            reply_subject = f"Re: {original_subject}"
            if not reply_subject.lower().startswith("re:"):
                reply_subject = f"Re: {original_subject}"
            
            # Prepare professional auto-reply message
            reply_body = f"""Dear Sender,

Thank you for your email. This is an automated response to confirm that your message has been received.

Your email has been logged in our system and will be reviewed shortly. We will get back to you as soon as possible.

If your matter is urgent, please consider marking your email as high priority or contacting us through alternative channels.

Best regards,
Automated Email System
---
This is an automated message. Please do not reply to this email.
"""
            
            # Create the reply email
            reply_msg = MIMEMultipart()
            reply_msg['From'] = self.gmail_user
            reply_msg['To'] = original_sender
            reply_msg['Subject'] = reply_subject
            
            # Add In-Reply-To header for proper threading
            original_message_id = original_msg.get("Message-ID", "")
            if original_message_id:
                reply_msg['In-Reply-To'] = original_message_id
                reply_msg['References'] = original_message_id
            
            reply_msg.attach(MIMEText(reply_body, 'plain', 'utf-8'))
            
            # Send the email
            self.smtp_server.send_message(reply_msg)
            
            logger.info(f"Auto-reply sent to: {original_sender} | Subject: {reply_subject}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send auto-reply: {e}")
            return False
    
    def save_email_as_markdown(self, subject, body, received_date, email_id=None):
        """Save email as markdown file in Capture folder"""
        try:
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            unique_id = f"email_{timestamp_str}_{hash(subject) % 10000:04d}"
            filename = f"{unique_id}.md"
            filepath = self.capture_folder / filename
            
            markdown_content = f"""# {subject}

**ID:** {unique_id}
**Received:** {received_date}
**Status:** Inbox
**Priority:** Medium

## Email Body

{body}
"""
            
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
            status, messages = self.mail.search(None, 'UNSEEN')
            if status != 'OK':
                return []
            
            email_ids = messages[0].split()
            return email_ids
            
        except Exception as e:
            logger.error(f"Error getting unread emails: {e}")
            return []
    
    def process_new_emails(self):
        """
        Process any new unread emails.
        
        For each email:
        1. Fetch and parse the email
        2. Save as markdown file
        3. Check if auto-reply should be sent
        4. Send auto-reply if eligible
        5. Track statistics
        
        Returns:
            int: Number of emails processed
        """
        try:
            email_ids = self.get_unread_emails()
            
            if not email_ids:
                return 0
            
            processed_count = 0
            replies_sent_count = 0
            
            for email_id in email_ids:
                try:
                    # Fetch the email
                    status, msg_data = self.mail.fetch(email_id, '(RFC822)')
                    
                    if status != 'OK':
                        continue
                    
                    # Parse the email
                    raw_email = msg_data[0][1]
                    msg = email.message_from_bytes(raw_email)
                    
                    # Extract metadata
                    subject = self.decode_mime_words(msg.get("Subject", "No Subject"))
                    body = self.get_email_body(msg)
                    received_date = msg.get("Date", datetime.now().isoformat())
                    sender_email = self.get_email_sender(msg)
                    message_id = self.get_message_id(msg)
                    
                    # Save as markdown file
                    filepath = self.save_email_as_markdown(subject, body, received_date, email_id)
                    
                    if filepath:
                        processed_count += 1
                        self.session_stats['emails_processed'] += 1
                        logger.info(f"Processed email #{processed_count}: {subject[:50]}...")
                        
                        # Mark as read
                        self.mail.store(email_id, '+FLAGS', '\\Seen')
                        
                        # Check if we should send auto-reply
                        should_reply, reason = self.should_auto_reply(
                            msg, sender_email, subject, body
                        )
                        
                        if should_reply:
                            if self.send_auto_reply(msg, subject, sender_email):
                                replies_sent_count += 1
                                self.session_stats['replies_sent'] += 1
                                
                                # Track to prevent duplicate replies
                                if message_id:
                                    self.replied_message_ids.add(message_id)
                        else:
                            logger.debug(f"Skipping auto-reply for {subject[:30]}...: {reason}")
                
                except Exception as e:
                    logger.error(f"Error processing email ID {email_id}: {e}")
                    continue
            
            if processed_count > 0:
                logger.info(f"Processed {processed_count} new email(s), sent {replies_sent_count} auto-reply(ies)")
                
                # Call skills functions after processing emails
                try:
                    if hasattr(self.skills_module, 'process_inbox'):
                        self.skills_module.process_inbox()
                        logger.info("Called process_inbox() from skills.py")
                    
                    if hasattr(self.skills_module, 'update_dashboard'):
                        # Pass session stats to update_dashboard
                        self.skills_module.update_dashboard(
                            auto_replies_sent=self.session_stats['replies_sent']
                        )
                        logger.info("Called update_dashboard() from skills.py")
                
                except Exception as e:
                    logger.error(f"Error calling skills functions: {e}")
            
            return processed_count
            
        except Exception as e:
            logger.error(f"Error in process_new_emails: {e}")
            return 0
    
    def get_session_stats(self):
        """Get current session statistics"""
        return {
            **self.session_stats,
            'duration': str(datetime.now() - self.session_stats['start_time']) if self.session_stats['start_time'] else None,
        }
    
    def log_session_summary(self):
        """Log a summary of the current session"""
        stats = self.get_session_stats()
        logger.info("=" * 50)
        logger.info("SESSION SUMMARY")
        logger.info("=" * 50)
        logger.info(f"Start Time: {stats['start_time']}")
        logger.info(f"Duration: {stats['duration']}")
        logger.info(f"Emails Processed: {stats['emails_processed']}")
        logger.info(f"Auto Replies Sent: {stats['replies_sent']}")
        logger.info("=" * 50)
    
    def run(self):
        """Main loop to monitor Gmail"""
        logger.info("Starting Gmail watcher...")
        self.session_stats['start_time'] = datetime.now()
        
        # Load credentials
        if not self.load_credentials():
            logger.error("Cannot proceed without valid credentials")
            return
        
        # Connect to Gmail IMAP
        if not self.connect_to_gmail_imap():
            logger.error("Cannot proceed without connecting to Gmail IMAP")
            return
        
        # Connect to Gmail SMTP
        if not self.connect_to_gmail_smtp():
            logger.warning("SMTP connection failed. Auto-reply feature will be disabled.")
            logger.warning("You can still receive and process emails.")
        
        try:
            while True:
                logger.debug("Checking for new emails...")
                
                # Refresh IMAP connection if needed
                if not self.refresh_imap_connection():
                    logger.error("Could not reconnect to Gmail IMAP, stopping watcher")
                    break
                
                # Refresh SMTP connection if needed (for auto-replies)
                if self.smtp_connected:
                    self.refresh_smtp_connection()
                
                # Process any new emails
                new_emails_count = self.process_new_emails()
                
                # Wait before next check (avoid excessive API calls)
                time.sleep(30)  # Check every 30 seconds
                
        except KeyboardInterrupt:
            logger.info("Gmail watcher stopped by user")
            self.log_session_summary()
        except Exception as e:
            logger.error(f"Unexpected error in main loop: {e}")
        finally:
            # Log final session summary
            self.log_session_summary()
            
            # Close IMAP connection
            if self.mail:
                try:
                    self.mail.close()
                    self.mail.logout()
                except:
                    pass
                logger.info("Disconnected from Gmail IMAP")
            
            # Close SMTP connection
            if self.smtp_server:
                try:
                    self.smtp_server.quit()
                except:
                    pass
                logger.info("Disconnected from Gmail SMTP")
    
    def send_test_reply(self, test_email):
        """
        Send a test auto-reply to verify SMTP configuration.
        
        Args:
            test_email: Email address to send test reply to
            
        Returns:
            bool: True if test email was sent successfully
        """
        try:
            if not self.refresh_smtp_connection():
                logger.error("Cannot send test email: SMTP connection failed")
                return False
            
            subject = "Test Auto-Reply - Gmail Watcher System"
            body = """This is a test email from the Gmail Watcher auto-reply system.

If you received this email, it means the SMTP configuration is working correctly.

Best regards,
Automated Email System
"""
            
            msg = MIMEMultipart()
            msg['From'] = self.gmail_user
            msg['To'] = test_email
            msg['Subject'] = subject
            msg.attach(MIMEText(body, 'plain', 'utf-8'))
            
            self.smtp_server.send_message(msg)
            logger.info(f"Test email sent to: {test_email}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send test email: {e}")
            return False


def main():
    """Main function to run the Gmail watcher"""
    watcher = GmailWatcher()
    watcher.run()


if __name__ == "__main__":
    main()
