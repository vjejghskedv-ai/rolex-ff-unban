ROLEX FF UNBAN - Flask starter project
=======================================

WHAT IS INCLUDED
- UID application page (UID first), UTR and payment screenshot upload.
- Three-dot menu: Home, Make Your Own Bot, Admin Panel.
- Make Your Own Bot form: BotFather token, Telegram numeric Admin ID, ₹150 default fee, UTR and payment screenshot.
- Admin panel: view receipt screenshots, approve/reject applications and bot requests, configure UPI ID, QR image, application fee and bot fee.
- Bot token is encrypted at rest with Fernet. Admin page never displays the token.
- After admin approves a bot request, the app validates/configures its Telegram webhook. The bot replies to /start or text messages with a button linking to the UID portal.

IMPORTANT LIMITATIONS / HONESTY
- This is an independent application portal. It cannot unban Free Fire accounts, access Garena systems, or guarantee any outcome. Do not collect game passwords or OTPs.
- The customer bot currently sends users to the shared website UID application portal; it is not a separate isolated tenant checkout. Do not advertise tenant-specific payments until that feature is built.
- Manual UPI screenshots are not proof of payment. Admin must independently verify the UTR in their bank/UPI app before approval.
- For public production use, use persistent disk/database and backups. Render's default ephemeral filesystem can lose SQLite data and uploaded screenshots on redeploy/restart. Add persistent storage before accepting real users.
- Protect admin credentials, rotate secrets if exposed, use HTTPS, and keep .env out of GitHub. Use a separate Telegram bot token only for this service.
- This starter has not been independently security-audited. Test with dummy data and a test bot before public launch.

LOCAL RUN (Termux / Linux)
1. Install Python 3.11+ and unzip this project.
2. pip install -r requirements.txt
3. Generate encryption key:
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
4. Set environment variables (replace values):
   export FLASK_SECRET='a-long-random-secret'
   export ADMIN_PASSWORD='your-strong-admin-password'
   export ADMIN_ID='7538021889'
   export APP_ENCRYPTION_KEY='paste-generated-fernet-key'
   export PUBLIC_BASE_URL='https://your-public-domain.example'
5. Run locally: python app.py
6. Admin panel: http://127.0.0.1:5000/admin
   Home: http://127.0.0.1:5000/

PUBLIC DEPLOYMENT (Render)
- Upload the extracted project files to a GitHub repository. Do NOT upload .env, database files, uploads, or real tokens.
- Create a Render Web Service connected to the repo.
- Build command: pip install -r requirements.txt
- Start command: gunicorn app:app
- Add the environment variables listed above in Render. PUBLIC_BASE_URL must be the exact HTTPS Render URL.
- Add persistent disk mounted at the project data path, or migrate SQLite and uploads to managed persistent services before production.
- Do not treat the site as ready for real payments until persistence, backups, HTTPS, admin access, and payment verification are tested.

SECURITY NOTES
- Bot tokens are encrypted only when APP_ENCRYPTION_KEY is configured. Bot-request submission is disabled without a valid key.
- Keep the encryption key stable and backed up securely. If lost, stored tokens cannot be decrypted.
- Never share the admin password or bot tokens. If a token is exposed, revoke it through BotFather and create a new one.
