# Put the bot on a $6/month server (watch-only)

The bot runs in **watch-only** mode: it reads public prices, logs what it *would* do, and
messages you on Telegram. It sends **no orders** and needs **no Binance API key**.

Time needed: about 30 minutes. Every grey box is copy-paste.

## 1. Rent the server (you, about 5 minutes)
- Any provider's cheapest Linux server is enough (1 GB RAM, about $6/month). Pick **Ubuntu 24.04**.
- Pick a region **outside the USA**, such as Singapore, Frankfurt or Amsterdam. Binance blocks US servers.
- Choose SSH-key login if offered. The provider shows you the server's IP address.

## 2. Log in and set up (copy-paste)
From your computer's terminal (Windows: PowerShell), replacing `SERVER_IP`:

    ssh root@SERVER_IP

Then on the server:

    apt update && apt install -y python3-venv git
    adduser --disabled-password --gecos "" fund
    timedatectl set-ntp true

## 3. Get the code onto the server
Your GitHub repo is private, so give the server a **read-only deploy key**:

    sudo -u fund mkdir -p -m 700 /home/fund/.ssh
    sudo -u fund ssh-keygen -t ed25519 -N "" -f /home/fund/.ssh/id_ed25519
    cat /home/fund/.ssh/id_ed25519.pub

Copy the line it prints. On GitHub go to your `miba` repo → Settings → Deploy keys → Add deploy key.
Paste it and leave **"Allow write access" unticked**. Then (answer `yes` if asked "Are you sure you want to continue connecting?"):

    sudo -u fund git clone -b claude/lucid-davinci-2tnzon git@github.com:syahrulnazmi95/miba.git /home/fund/miba
    sudo -u fund python3 -m venv /home/fund/miba/.venv
    sudo -u fund /home/fund/miba/.venv/bin/pip install -r /home/fund/miba/fund/requirements.txt

## 4. Telegram secrets (on the server only, never in chat or git)
1. In Telegram, send any message to the bot you made with @BotFather.
2. In your browser, open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` and find `"chat":{"id":NUMBER`. That number is your chat id.
3. On the server:

        nano /etc/fund-bot.env

    Type these two lines with your real values, then save (Ctrl+O, Enter, Ctrl+X):

        TELEGRAM_BOT_TOKEN=paste-token-here
        TELEGRAM_CHAT_ID=paste-number-here

    Then:

        chown root:fund /etc/fund-bot.env && chmod 640 /etc/fund-bot.env

## 5. Test one cycle

    cd /home/fund/miba && sudo -u fund bash -c 'set -a; . /etc/fund-bot.env; .venv/bin/python -m fund.bot.watch --once'

You should see the market regime and a list of signals (often empty).

## 6. Run it 24/7 (restarts by itself, survives reboots)

    cp /home/fund/miba/fund/deploy/fund-bot.service /etc/systemd/system/
    systemctl daemon-reload && systemctl enable --now fund-bot
    systemctl status fund-bot --no-pager

Telegram should say **"Fund bot started in WATCH-ONLY mode"**.

## Everyday commands
| What | Command |
|---|---|
| Is it running? | `systemctl status fund-bot --no-pager` |
| Live log | `journalctl -u fund-bot -f` |
| What it would have bought | `cat /home/fund/miba/fund/logs/signals.csv` |
| Get code updates | `cd /home/fund/miba && sudo -u fund git pull && systemctl restart fund-bot` |
| Stop it | `systemctl stop fund-bot` |
| Restart after the drawdown brake | `cd /home/fund/miba && sudo -u fund .venv/bin/python -m fund.bot.restart` |

## Switching from watch-only to PAPER (pretend money, real prices)
Paper mode needs a passed exam for the strategy version in `fund/config.yaml` (v2 has one).
1. Ask Claude to "start paper". It sets `watch_only: false` (with `mode: paper`) in git.
2. On the server:

        cd /home/fund/miba && sudo -u fund git pull && systemctl restart fund-bot

Telegram says **"Fund bot started in PAPER mode"**. The 30-day paper clock starts at the first
paper cycle (`fund/state/paper_started.txt`). Every buy and sell goes to Telegram and to
`fund/logs/trades.csv`, and the ledger is in `fund/state/paper_ledger.json`.

## What it never does
Send orders, hold API keys, move money out of your account, or switch itself to paper or live.
There is no live (real money) connector yet. Live needs 30 paper days, a live connector
reviewed by RISK, and you typing "go live".
