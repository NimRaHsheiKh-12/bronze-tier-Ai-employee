# Gmail App Password Setup Guide

## Quick Summary

| Question                        | Answer                                     |
| ------------------------------- | ------------------------------------------ |
| App Password not visible?       | Usually appears 24h after enabling 2FA     |
| Disable "Skip password"?        | **No** - keep it enabled                   |
| Blocked by Advanced Protection? | **Yes** - must leave Advanced Protection   |
| Workspace account?              | Admin may have disabled app passwords      |
| Modern alternative?             | **OAuth2** (see `gmail_watcher_oauth2.py`) |

---

## Step-by-Step: Enable App Password

### Prerequisites Check

1. **2-Step Verification must be ON** ✅ (You have this)
2. **Not enrolled in Advanced Protection Program**
3. **Not a Workspace account with admin restrictions**

### Generate App Password

1. Go to: https://myaccount.google.com/security

2. Under "How you sign in to Google", click **2-Step Verification**
   - You may need to sign in again

3. **Scroll to the BOTTOM** of the 2FA page

4. Look for **App passwords** section:
   ```
   ┌─────────────────────────────────────┐
   │ App passwords                       │
   │ Select app & device to generate     │
   │ a 16-character password             │
   │                                     │
   │ [Select app ▼] [Select device ▼]    │
   │              [GENERATE]             │
   └─────────────────────────────────────┘
   ```

5. Select:
   - App: **Mail** (or "Other")
   - Device: **Other (Custom name)** → Enter "Gmail Watcher"

6. Click **GENERATE**

7. Copy the 16-character password (format: `xxxx xxxx xxxx xxxx`)

8. **Important**: Save it immediately - you can't view it again!

### If App Password Option is Missing

Try these in order:

1. **Wait 24 hours** after enabling 2FA
2. **Sign out completely** → Clear browser cache → Sign in again
3. **Try incognito/private browsing mode**
4. **Try a different browser**
5. **Check if enrolled in Advanced Protection**:
   - Go to: https://security.google.com/settings/security/advanced
   - If enrolled, you must leave the program to use app passwords
6. **Check Workspace admin settings** (if using work/school account):
   - Admin Console → Security → Access and data control → App passwords

---

## Configure Your Credentials

Edit `gmail_credentials.json`:

```json
{
  "email": "sheikhnimra399@gmail.com",
  "app_password": "abcd efgh ijkl mnop"
}
```

Replace `abcd efgh ijkl mnop` with your actual 16-character app password.

**Note**: Spaces are optional - both `abcd efgh ijkl mnop` and `abcdefghijklmnop` work.

---

## Run the Watcher

### Option A: IMAP + App Password (Recommended for simplicity)

```bash
# No additional packages needed - uses Python built-ins
python gmail_watcher_imap.py
```

### Option B: OAuth2 (If App Password unavailable)

```bash
# Install dependencies first
pip install -r requirements.txt

# Run OAuth2 watcher (browser will open for auth)
python gmail_watcher_oauth2.py
```

**First run only**: A browser window opens. Sign in and grant permission. A `token.json` file is created for future runs.

---

## Security Best Practices

### ✅ Do:
- Use **App Password** instead of your real password
- Store `gmail_credentials.json` securely
- Add `gmail_credentials.json` to `.gitignore`
- Use **OAuth2** for production apps
- Review connected apps periodically: https://myaccount.google.com/permissions

### ❌ Don't:
- Never commit credentials to Git
- Never share your app password
- Never use your regular Gmail password in code
- Don't skip 2FA

---

## Troubleshooting

### "Invalid credentials" error
- Double-check the app password (16 characters, no typos)
- Ensure 2FA is enabled
- Try regenerating a new app password

### "Application-specific password required"
- You're using your regular password instead of an app password
- Generate an app password and update `gmail_credentials.json`

### "This account has Advanced Protection enabled"
- You must leave Advanced Protection to use app passwords
- Or use OAuth2 instead (more secure anyway)

### OAuth2: "Redirect URI mismatch"
- In Google Cloud Console, ensure redirect URI includes: `http://localhost:8080/`
- Or use `http://localhost/` depending on your setup

---

## File Structure

```
my_vault/
├── gmail_watcher_imap.py      # IMAP + App Password version
├── gmail_watcher_oauth2.py    # OAuth2 version (modern alternative)
├── gmail_credentials.json     # Your credentials (DO NOT COMMIT)
├── credentials.json           # OAuth2 client secrets (if using OAuth2)
├── token.json                 # OAuth2 token (auto-generated)
├── Capture/                   # Saved emails appear here
│   ├── 20260217_120000_Subject.md
│   └── ...
├── Inbox/
├── Done/
└── Dashboard.md
```

---

## Quick Start Checklist

- [ ] 2-Step Verification is ON
- [ ] Wait 24h if just enabled 2FA
- [ ] Generate App Password at myaccount.google.com/security
- [ ] Update `gmail_credentials.json` with email + app_password
- [ ] Run: `python gmail_watcher_imap.py`
- [ ] Check `Capture/` folder for saved emails

If App Password fails:
- [ ] Install: `pip install -r requirements.txt`
- [ ] Download OAuth2 credentials from Google Cloud Console
- [ ] Save as `credentials.json`
- [ ] Run: `python gmail_watcher_oauth2.py`
