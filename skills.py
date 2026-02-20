"""
Skills Module - Email Processing Hooks

Provides integration points for the Gmail watcher:
- process_inbox(): Process emails in Capture folder (move to Needs_Action)
- update_dashboard(): Update Dashboard.md with task counts
- Auto-reply support (structured for future enhancement)
"""

import os
from datetime import datetime

# ============================================================================
# CONFIGURATION
# ============================================================================

# Use current directory as vault path
VAULT_PATH = os.path.dirname(os.path.abspath(__file__))
INBOX_DIR = os.path.join(VAULT_PATH, "Inbox")
CAPTURE_DIR = os.path.join(VAULT_PATH, "Capture")
NEEDS_ACTION_DIR = os.path.join(VAULT_PATH, "Needs_Action")
DONE_DIR = os.path.join(VAULT_PATH, "Done")
DASHBOARD_FILE = os.path.join(VAULT_PATH, "Dashboard.md")


# ============================================================================
# DIRECTORY MANAGEMENT
# ============================================================================

def ensure_directories():
    """Ensure all required directories exist"""
    for dir_path in [INBOX_DIR, CAPTURE_DIR, NEEDS_ACTION_DIR, DONE_DIR]:
        os.makedirs(dir_path, exist_ok=True)


# ============================================================================
# FILE OPERATIONS
# ============================================================================

def update_status_in_file(file_path, new_status):
    """Update the status field in the markdown header"""
    try:
        with open(file_path, 'r+', encoding='utf-8') as f:
            lines = f.readlines()
            f.seek(0)
            for line in lines:
                if line.lower().startswith("status:"):
                    f.write(f"status: {new_status}\n")
                else:
                    f.write(line)
            f.truncate()
    except Exception as e:
        print(f"[ERROR] Failed to update status in {file_path}: {e}")


def move_file(src, dest):
    """Move a file, handling duplicates by adding counter"""
    counter = 1
    original_dest = dest
    while os.path.exists(dest):
        name, ext = os.path.splitext(original_dest)
        dest = f"{name}_{counter}{ext}"
        counter += 1
    os.rename(src, dest)
    return dest


# ============================================================================
# INBOX PROCESSING
# ============================================================================

def process_inbox():
    """
    Move all files from Capture → Needs_Action and update status.
    
    This is called by the Gmail watcher after new emails are saved.
    The watcher handles the initial save to Capture, then this function
    moves them to Needs_Action for user review.
    """
    ensure_directories()
    
    if not os.path.exists(CAPTURE_DIR):
        return 0
    
    files = [f for f in os.listdir(CAPTURE_DIR) if f.lower().endswith(('.md', '.txt'))]
    moved_count = 0
    
    for file in files:
        src = os.path.join(CAPTURE_DIR, file)
        if os.path.isfile(src):
            dest = os.path.join(NEEDS_ACTION_DIR, file)
            dest = move_file(src, dest)
            update_status_in_file(dest, "Needs_Action")
            moved_count += 1
    
    return moved_count


def complete_task(file_name):
    """
    Move a file from Needs_Action → Done, update status, add completed timestamp.
    
    Args:
        file_name: Name of the file to complete
    """
    ensure_directories()
    src = os.path.join(NEEDS_ACTION_DIR, file_name)
    
    if not os.path.exists(src):
        print(f"[ERROR] File not found in Needs_Action: {file_name}")
        return False
    
    dest = os.path.join(DONE_DIR, file_name)
    dest = move_file(src, dest)
    
    # Update status and add completed timestamp
    try:
        with open(dest, 'r+', encoding='utf-8') as f:
            lines = f.readlines()
            f.seek(0)
            for line in lines:
                if line.lower().startswith("status:"):
                    f.write("status: Done\n")
                else:
                    f.write(line)
            f.write(f"\ncompleted: {datetime.now().isoformat()}\n")
            f.truncate()
    except Exception as e:
        print(f"[ERROR] Failed to update {dest}: {e}")
        return False
    
    return True


def process_completed_tasks():
    """
    Scan Needs_Action folder for tasks with completed checkboxes.
    Move files with "- [x]" to Done folder.
    
    Returns:
        int: Number of tasks completed
    """
    ensure_directories()
    completed_count = 0

    if not os.path.exists(NEEDS_ACTION_DIR):
        return 0
    
    files = os.listdir(NEEDS_ACTION_DIR)
    for file in files:
        if not file.lower().endswith(('.md', '.txt')):
            continue

        file_path = os.path.join(NEEDS_ACTION_DIR, file)
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Check if task has completion marker "- [x]"
            if "- [x]" in content:
                if complete_task(file):
                    completed_count += 1
        except Exception as e:
            print(f"[ERROR] Failed to process {file}: {e}")

    return completed_count


# ============================================================================
# DASHBOARD MANAGEMENT
# ============================================================================

def count_files_in_directory(directory):
    """Count markdown and text files in a directory"""
    if not os.path.exists(directory):
        return 0
    return len([f for f in os.listdir(directory) if f.lower().endswith(('.md', '.txt'))])


def update_dashboard():
    """
    Count tasks in all folders and update Dashboard.md.
    """
    ensure_directories()

    # Count files in each directory
    inbox_count = count_files_in_directory(INBOX_DIR)
    capture_count = count_files_in_directory(CAPTURE_DIR)
    needs_action_count = count_files_in_directory(NEEDS_ACTION_DIR)
    done_count = count_files_in_directory(DONE_DIR)

    # Total active tasks (Capture + Needs_Action)
    active_count = capture_count + needs_action_count

    # Write dashboard
    with open(DASHBOARD_FILE, 'w', encoding='utf-8') as f:
        f.write("# Dashboard\n\n")
        f.write(f"- Inbox tasks: {inbox_count}\n")
        f.write(f"- Capture tasks: {capture_count}\n")
        f.write(f"- Needs_Action tasks: {needs_action_count}\n")
        f.write(f"- Active tasks: {active_count}\n")
        f.write(f"- Done tasks: {done_count}\n")
        f.write(f"- Last updated: {datetime.now().isoformat()}\n")


# ============================================================================
# AUTO-REPLY SUPPORT (Future Enhancement)
# ============================================================================

def can_send_auto_reply(email_content: str) -> bool:
    """
    Determine if an email qualifies for auto-reply.
    
    This is a placeholder for future auto-reply logic.
    Override this function to implement custom auto-reply rules.
    
    Args:
        email_content: The content of the received email
        
    Returns:
        bool: True if auto-reply should be sent
    """
    # Placeholder - always returns False for now
    # Future implementation could check for:
    # - Specific keywords
    # - Known senders
    # - Time of day
    # - Email priority
    return False


def send_auto_reply(original_email: dict) -> bool:
    """
    Send an auto-reply to the original sender.
    
    This is a placeholder for future auto-reply functionality.
    Override this function to implement custom auto-reply behavior.
    
    Args:
        original_email: Dictionary containing email metadata:
            - from: Sender email address
            - subject: Original subject
            - body: Original email body
            - id: Email UID
            
    Returns:
        bool: True if auto-reply was sent successfully
    """
    # Placeholder - logs intent but doesn't send
    print(f"[AUTO-REPLY] Would reply to: {original_email.get('from', 'unknown')}")
    print(f"[AUTO-REPLY] Subject: Re: {original_email.get('subject', 'No Subject')}")
    
    # When implemented, this would:
    # 1. Connect to Gmail SMTP
    # 2. Compose reply
    # 3. Send email
    # 4. Call increment_auto_replies()
    
    return False


def process_auto_replies(emails: list) -> int:
    """
    Process a list of emails and send auto-replies where appropriate.
    
    Args:
        emails: List of email dictionaries to process
        
    Returns:
        int: Number of auto-replies sent
    """
    replies_sent = 0
    
    for email_data in emails:
        if can_send_auto_reply(email_data.get('body', '')):
            if send_auto_reply(email_data):
                replies_sent += 1
                increment_auto_replies()
    
    return replies_sent
