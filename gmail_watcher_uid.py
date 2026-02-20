"""
Gmail IMAP Watcher with UID Tracking - Bronze Tier Hackathon

Features:
- Ignores all old emails on first run (UID-based tracking)
- Only processes NEW unread emails after first run
- Saves emails to Capture folder as markdown with metadata
- Moves processed emails to Needs_Action folder
- Updates Dashboard.md with task counts
- Clean, professional terminal output with visual separators
- Fully autonomous operation
"""

import os
import sys
import time
import imaplib
import email
from email.header import decode_header
from email.message import Message
import json
from datetime import datetime
import logging
from pathlib import Path
import importlib.util
import re

# ============================================================================
# CONFIGURATION
# ============================================================================

CHECK_INTERVAL = 30  # seconds between email checks
LOG_FILE = 'gmail_watcher.log'

# Visual separators for clean output
SEPARATOR = "=" * 50
SUB_SEPARATOR = "-" * 35

# Emoji indicators
EMOJI_CONNECT = "📡"
EMOJI_WATCHING = "👁️"
EMOJI_NEW_EMAIL = "📧"
EMOJI_PROCESSING = "→"
EMOJI_SAVE = "💾"
EMOJI_MOVE = "📂"
EMOJI_DASHBOARD = "📊"
EMOJI_UID = "🔖"
EMOJI_SUCCESS = "✓"
EMOJI_ERROR = "✗"


# ============================================================================
# LOGGING SETUP - INFO LEVEL ONLY
# ============================================================================

def setup_logging():
    """Configure logging with clean format"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(LOG_FILE, encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )
    return logging.getLogger(__name__)


logger = setup_logging()


# ============================================================================
# GMAIL WATCHER CLASS
# ============================================================================

class GmailWatcher:
    """
    Gmail IMAP watcher with UID-based tracking.

    On first run: Records the highest UID and ignores all existing emails.
    On subsequent runs: Only processes emails with UID > last recorded UID.
    """

    IMAP_SERVER = 'imap.gmail.com'
    IMAP_PORT = 993

    def __init__(self, credentials_path="gmail_credentials.json", last_uid_file="last_uid.txt"):
        self.credentials_path = credentials_path
        self.last_uid_file = Path(last_uid_file)

        self.gmail_user = None
        self.gmail_app_password = None

        # Vault paths
        self.base_dir = Path(__file__).parent
        self.capture_folder = self.base_dir / "Capture"
        self.needs_action_folder = self.base_dir / "Needs_Action"

        # Ensure folders exist
        self.capture_folder.mkdir(exist_ok=True)
        self.needs_action_folder.mkdir(exist_ok=True)

        # Skills module
        self.skills_module = None
        self._load_skills_module()

        # IMAP connection
        self.mail = None

        # Track last processed UID
        self.last_uid = 0

        # Session stats
        self.emails_processed_session = 0

    # ------------------------------------------------------------------------
    # Module Loading
    # ------------------------------------------------------------------------

    def _load_skills_module(self):
        """Load skills.py module dynamically"""
        skills_path = self.base_dir / "skills.py"
        if skills_path.exists():
            try:
                spec = importlib.util.spec_from_file_location("skills", skills_path)
                self.skills_module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(self.skills_module)
            except Exception as e:
                logger.warning(f"Could not load skills.py: {e}")
        else:
            logger.warning("skills.py not found")

    # ------------------------------------------------------------------------
    # Credentials & Connection
    # ------------------------------------------------------------------------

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

            return True

        except FileNotFoundError:
            logger.error(f"Credentials file not found: {self.credentials_path}")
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
            return True
        except imaplib.IMAP4.error as e:
            error_msg = str(e).lower()
            if 'application-specific password' in error_msg or 'app password' in error_msg:
                logger.error("Authentication failed. You need an App Password.")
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
            except Exception:
                pass
            self.mail = None

    # ------------------------------------------------------------------------
    # UID Tracking
    # ------------------------------------------------------------------------

    def _load_last_uid(self) -> int:
        """Load the last processed UID from file"""
        if self.last_uid_file.exists():
            try:
                with open(self.last_uid_file, 'r', encoding='utf-8') as f:
                    return int(f.read().strip())
            except (ValueError, IOError) as e:
                logger.warning(f"Could not read last_uid.txt: {e}")
                return 0
        return 0

    def _save_last_uid(self, uid: int):
        """Save the last processed UID to file"""
        try:
            with open(self.last_uid_file, 'w', encoding='utf-8') as f:
                f.write(str(uid))
        except IOError as e:
            logger.error(f"Failed to save last UID: {e}")

    def _get_highest_uid(self) -> int:
        """Get the highest UID currently in the inbox"""
        try:
            status, data = self.mail.search(None, 'ALL')
            if status != 'OK':
                return 0

            email_ids = data[0].split()
            if not email_ids:
                return 0

            return int(email_ids[-1])
        except Exception as e:
            logger.error(f"Error getting highest UID: {e}")
            return 0

    # ------------------------------------------------------------------------
    # Email Processing Helpers
    # ------------------------------------------------------------------------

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

    def _get_email_body(self, msg: Message) -> str:
        """Extract plain text body from email"""
        body = ""

        if msg.is_multipart():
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
        invalid_chars = r'[<>:"/\\|?*]'
        sanitized = re.sub(invalid_chars, '_', name)
        return sanitized[:50]

    # ------------------------------------------------------------------------
    # Email Save & Move Operations
    # ------------------------------------------------------------------------

    def _save_email_as_markdown(self, email_id: int, subject: str, sender: str,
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
| **ID** | {email_id} |
| **From** | {sender_escaped} |
| **Received** | {received_date} |
| **Saved** | {datetime.now().isoformat()} |
| **Status** | Inbox |
| **Priority** | Medium |

---

## Content

{body_escaped}
"""
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(markdown)
            return filepath
        except Exception as e:
            logger.error(f"Failed to save email: {e}")
            return None

    def _move_to_needs_action(self, filepath: Path) -> bool:
        """Move email from Capture to Needs_Action folder"""
        try:
            dest = self.needs_action_folder / filepath.name
            # Handle duplicate filenames
            counter = 1
            original_dest = dest
            while dest.exists():
                name, ext = os.path.splitext(original_dest)
                dest = Path(f"{name}_{counter}{ext}")
                counter += 1
            os.rename(filepath, dest)
            return True
        except Exception as e:
            logger.error(f"Failed to move email: {e}")
            return False

    # ------------------------------------------------------------------------
    # Skills Integration
    # ------------------------------------------------------------------------

    def _call_skills_hooks(self):
        """Call skills.py hooks after processing emails"""
        if not self.skills_module:
            return

        try:
            # Process inbox (moves Capture → Needs_Action)
            if hasattr(self.skills_module, 'process_inbox'):
                # Note: We're handling the move ourselves, so this is for any additional processing
                pass

            # Update dashboard
            if hasattr(self.skills_module, 'update_dashboard'):
                self.skills_module.update_dashboard()
        except Exception as e:
            logger.warning(f"Skills hook error: {e}")

    # ------------------------------------------------------------------------
    # Main Email Processing
    # ------------------------------------------------------------------------

    def process_new_emails(self) -> int:
        """
        Process only NEW emails (UID > last_uid).

        Returns:
            int: Number of emails processed
        """
        try:
            self.mail.select('INBOX')

            # Search for UNSEEN emails
            status, data = self.mail.search(None, 'UNSEEN')
            if status != 'OK':
                return 0

            email_ids = data[0].split()
            if not email_ids:
                return 0

            processed = 0
            highest_processed_uid = self.last_uid

            for email_id_bytes in email_ids:
                email_id = int(email_id_bytes)

                # Skip emails we've already processed
                if email_id <= self.last_uid:
                    continue

                try:
                    # Fetch the email
                    status, msg_data = self.mail.fetch(email_id_bytes, '(RFC822)')
                    if status != 'OK':
                        continue

                    msg = email.message_from_bytes(msg_data[0][1])

                    # Extract headers
                    subject = self._decode_mime_words(msg.get('Subject', 'No Subject'))
                    sender = self._decode_mime_words(msg.get('From', 'Unknown'))
                    received_date = self._decode_mime_words(msg.get('Date', ''))

                    # Extract body
                    body = self._get_email_body(msg)

                    # Display new email notification
                    print(f"\n{SUB_SEPARATOR}")
                    print(f"{EMOJI_NEW_EMAIL} New email detected: {subject}")
                    print(f"{EMOJI_PROCESSING} Processing UID {email_id}...")

                    # Save to Capture folder
                    filepath = self._save_email_as_markdown(
                        email_id, subject, sender, body, received_date
                    )

                    if filepath:
                        print(f"{EMOJI_SAVE} Saved to Capture")

                        # Move to Needs_Action
                        if self._move_to_needs_action(filepath):
                            print(f"{EMOJI_MOVE} Moved to Needs_Action")

                        # Mark as read in Gmail
                        self.mail.store(email_id_bytes, '+FLAGS', '\\Seen')

                        processed += 1
                        highest_processed_uid = max(highest_processed_uid, email_id)
                        self.emails_processed_session += 1

                except Exception as e:
                    logger.error(f"Error processing email UID {email_id}: {e}")
                    continue

            # Save the highest UID we processed
            if processed > 0:
                self._save_last_uid(highest_processed_uid)

            return processed

        except Exception as e:
            logger.error(f"Error in process_new_emails: {e}")
            return 0

    # ------------------------------------------------------------------------
    # Dashboard Update
    # ------------------------------------------------------------------------

    def _update_dashboard(self):
        """Update Dashboard.md with current counts"""
        try:
            if self.skills_module and hasattr(self.skills_module, 'update_dashboard'):
                self.skills_module.update_dashboard()
                print(f"{EMOJI_DASHBOARD} Dashboard updated")
        except Exception as e:
            logger.warning(f"Dashboard update failed: {e}")

    # ------------------------------------------------------------------------
    # Main Loop
    # ------------------------------------------------------------------------

    def run(self):
        """Main watcher loop"""
        print(f"\n{SEPARATOR}")
        print(f"{EMOJI_CONNECT} Gmail Watcher - Starting...")
        print(f"{SEPARATOR}\n")

        # Load credentials
        if not self.load_credentials():
            print(f"{EMOJI_ERROR} Cannot start without valid credentials")
            return

        # Connect to Gmail
        if not self.connect():
            print(f"{EMOJI_ERROR} Cannot start without Gmail connection")
            return

        print(f"{EMOJI_SUCCESS} Connected to Gmail")

        # Load or initialize last_uid
        self.last_uid = self._load_last_uid()

        # First run: record current highest UID and ignore all existing emails
        if self.last_uid == 0:
            print(f"\n{SUB_SEPARATOR}")
            print("First run detected - recording current inbox state...")
            highest_uid = self._get_highest_uid()
            if highest_uid > 0:
                self.last_uid = highest_uid
                self._save_last_uid(highest_uid)
                print(f"{EMOJI_UID} Recorded highest UID: {highest_uid}")
                print(f"All existing emails ({highest_uid} total) will be ignored.")
                print("Only NEW emails arriving after this will be processed.")
            else:
                print("Inbox is empty. Will process all new emails.")
                self._save_last_uid(0)
            print(f"{SUB_SEPARATOR}\n")

        # Start watching
        print(f"{EMOJI_WATCHING} Watching for new emails (UID > {self.last_uid})")
        print(f"Check interval: {CHECK_INTERVAL} seconds")
        print(f"{SEPARATOR}\n")

        try:
            while True:
                processed = self.process_new_emails()

                if processed > 0:
                    # Call skills hooks and update dashboard
                    self._call_skills_hooks()
                    self._update_dashboard()

                    print(f"\n{EMOJI_SUCCESS} Batch complete: {processed} new email(s) processed")
                    print(f"{SEPARATOR}\n")

                time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            print(f"\n\n{SEPARATOR}")
            print("Watcher stopped by user")
            print(f"Session total: {self.emails_processed_session} emails processed")
            print(f"{SEPARATOR}")
        except Exception as e:
            logger.error(f"Fatal error: {e}")
        finally:
            self.disconnect()


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    watcher = GmailWatcher()
    watcher.run()


if __name__ == "__main__":
    main()
