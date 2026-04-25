# MCP Server Deployment Guide

This guide covers deploying this FastAPI application as an MCP (Model Context Protocol) server on Oracle Cloud.

## Architecture Overview

```
User/Client
    ↓
MCP Server (Oracle Cloud)
    ├─→ Overleaf (authenticated scraping)
    ├─→ Google Gemini API (AI review generation)
    └─→ Returns structured review results
```

## Prerequisites

1. **Oracle Cloud Account** with a compute instance
2. **Overleaf Account** with access to documents you want to review
3. **Google Gemini API Key** from Google AI Studio

## Environment Configuration

Create a `.env` file with your credentials:

```bash
GEMINI_API_KEY=your_gemini_api_key_here
OVERLEAF_EMAIL=your_overleaf_email@example.com
OVERLEAF_PASSWORD=your_overleaf_password
```

**Security Note**: Keep these credentials secure! Never commit `.env` to version control.

## Deployment Steps

### 1. Set up Oracle Cloud Instance

```bash
# Connect to your Oracle instance
ssh ubuntu@your-oracle-instance-ip

# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.10+
sudo apt install python3.11 python3.11-venv python3-pip -y
```

### 2. Install Playwright Dependencies

Playwright requires system dependencies for browser automation:

```bash
# Install Playwright system dependencies
sudo apt install -y \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2

# Install Playwright browsers
python3 -m playwright install chromium
python3 -m playwright install-deps
```

### 3. Deploy Application

```bash
# Clone or upload your application
cd /opt
sudo mkdir sandbox_app
sudo chown $USER:$USER sandbox_app
cd sandbox_app

# Upload your files (or git clone)
# scp -r /local/path/* ubuntu@oracle-ip:/opt/sandbox_app/

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install fastapi uvicorn pydantic python-dotenv playwright google-generativeai

# Install Playwright browsers in venv
playwright install chromium

# Create .env file
nano .env  # Add your credentials
```

### 4. Test the Application

```bash
# Run the server
uvicorn main:app --host 0.0.0.0 --port 8000

# In another terminal, test it
curl -X POST http://localhost:8000/api/v1/submissions \
  -H "Content-Type: application/json" \
  -d '{"overleaf_url": "https://www.overleaf.com/your-document-url"}'
```

### 5. Set up Systemd Service (Production)

Create a systemd service file:

```bash
sudo nano /etc/systemd/system/overleaf-reviewer.service
```

Add this content:

```ini
[Unit]
Description=Overleaf Review API Service
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/sandbox_app
Environment="PATH=/opt/sandbox_app/.venv/bin"
ExecStart=/opt/sandbox_app/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start the service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable overleaf-reviewer
sudo systemctl start overleaf-reviewer
sudo systemctl status overleaf-reviewer
```

### 6. Configure Firewall

```bash
# Open port 8000 (or your chosen port)
sudo ufw allow 8000/tcp
sudo ufw enable
```

Also configure Oracle Cloud security list to allow inbound traffic on port 8000.

### 7. Optional: Set up Nginx Reverse Proxy

```bash
sudo apt install nginx -y
sudo nano /etc/nginx/sites-available/overleaf-reviewer
```

Add:

```nginx
server {
    listen 80;
    server_name your-domain.com;  # or your Oracle instance IP

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }
}
```

Enable the site:

```bash
sudo ln -s /etc/nginx/sites-available/overleaf-reviewer /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

## MCP Server Integration

To use this as an MCP server, you can:

1. **Expose REST API endpoints** (current implementation)
2. **Wrap with MCP protocol** using the Claude Agent SDK
3. **Add MCP server capabilities** for real-time streaming

Example MCP server wrapper (if needed):

```python
# Future: Add MCP protocol support
# See: https://modelcontextprotocol.io/docs
```

## API Usage

### Submit a Document for Review

```bash
curl -X POST http://your-oracle-ip:8000/api/v1/submissions \
  -H "Content-Type: application/json" \
  -d '{"overleaf_url": "https://www.overleaf.com/4476122726fykkyjnqmxft#43b2d0"}'
```

Response:
```json
{
  "status": "success",
  "data": {
    "submission_id": "uuid-here"
  }
}
```

### Check Status

```bash
curl http://your-oracle-ip:8000/api/v1/submissions/{submission_id}
```

Response:
```json
{
  "status": "success",
  "data": {
    "submission_id": "uuid-here",
    "status": "COMPLETED",
    "result": {
      "overall_score": 85,
      "major_issues": ["Issue 1", "Issue 2"],
      "typos": ["Typo 1"]
    },
    "error": null
  }
}
```

## Monitoring

### View Logs

```bash
# View service logs
sudo journalctl -u overleaf-reviewer -f

# View recent logs
sudo journalctl -u overleaf-reviewer --since "1 hour ago"
```

### Check Service Status

```bash
sudo systemctl status overleaf-reviewer
```

## Troubleshooting

### Playwright Browser Issues

If you get browser launch errors:

```bash
# Reinstall Playwright browsers
source /opt/sandbox_app/.venv/bin/activate
playwright install chromium
playwright install-deps
```

### Authentication Failures

- Verify Overleaf credentials in `.env`
- Check if Overleaf requires 2FA (not currently supported)
- Test login manually at https://www.overleaf.com/login

### Memory Issues

If the Oracle instance runs out of memory:

```bash
# Reduce uvicorn workers in systemd service
ExecStart=/opt/sandbox_app/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1

# Or add swap space
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

## Security Considerations

1. **Environment Variables**: Never expose `.env` file
2. **HTTPS**: Use Nginx with Let's Encrypt for SSL
3. **Rate Limiting**: Add rate limiting to prevent abuse
4. **Authentication**: Add API key authentication for production use
5. **Firewall**: Only open necessary ports

## Next Steps

1. Add rate limiting middleware
2. Implement API key authentication
3. Add request logging and monitoring
4. Set up SSL/HTTPS with Let's Encrypt
5. Add health check endpoints
6. Implement session caching for Overleaf to reduce login overhead
