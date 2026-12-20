'''PluralKit support.

PluralKit lets one Discord account post as several members: it deletes the
account's message and reposts it through a webhook with the member's name and
avatar. So for one GIF the bot sees two messages:

  1. the original, from the real account. If PluralKit is going to proxy it,
     we must leave it alone, or our reply would show the account's name.
  2. the proxied copy, from a webhook. PluralKit's API tells us which account
     sent it, so bypass ranks and replies still work without showing that
     account to everyone.
'''
import asyncio
import json
import os
import threading
import time
import discord
import requests

API = 'https://api.pluralkit.me/v2'
HEADERS = {'User-Agent': 'EpilepsyGuard Discord bot'}

# one shared connection: after the first request, lookups are much faster
_session = requests.Session()
_session.headers.update(HEADERS)

# how long PluralKit gets to proxy a message before we treat it as a normal one
PROXY_GRACE = 5.0
# longer for accounts we've seen use PluralKit, so a slow PluralKit never outs them
PROXY_GRACE_KNOWN = 10.0

# Accounts seen posting through PluralKit, learned from every proxied message and kept
# between restarts. They're protected even when PluralKit's API is slow or down.
KNOWN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pluralkit_users.json')
_known_lock = threading.Lock()


def _load_known():
    try:
        with open(KNOWN_FILE, encoding='utf-8') as f:
            return set(json.load(f))
    except (FileNotFoundError, ValueError):
        return set()


_known = _load_known()


def is_known(user_id):
    return user_id in _known


def remember(user_id):
    '''Add an account to the list of PluralKit users (saved straight away).'''
    if user_id in _known:
        return
    with _known_lock:
        _known.add(user_id)
        with open(KNOWN_FILE, 'w', encoding='utf-8') as f:
            json.dump(sorted(_known), f)


async def uses_pluralkit(user_id):
    '''True if this account may post through PluralKit: seen doing it, or has a system.'''
    return is_known(user_id) or await has_system(user_id)


_pk_webhooks = set()      # webhooks PluralKit posts through
_other_webhooks = set()   # webhooks of other bots: no need to ask about them again
_misses = {}              # webhook id -> lookups that found nothing
_learning = 0             # lookups running now, capped to stay inside PluralKit's rate limit


async def learn_from(message):
    '''A webhook posted: if it was PluralKit, remember the account behind it.'''
    global _learning
    if message.webhook_id in _other_webhooks or _learning >= 5:
        return
    _learning += 1
    try:
        info = await lookup_message(message.id, attempts=3)
    finally:
        _learning -= 1
    note_webhook(message.webhook_id, info)


def note_webhook(webhook_id, info):
    '''Record what a lookup found for a webhook's message.'''
    if info:
        remember(int(info['sender']))
        _pk_webhooks.add(webhook_id)
    elif webhook_id not in _pk_webhooks:
        _misses[webhook_id] = _misses.get(webhook_id, 0) + 1
        if _misses[webhook_id] >= 3:
            _other_webhooks.add(webhook_id)

_system_cache = {}  # Discord user id -> (has a system, time the answer expires)
SYSTEM_CACHE_SECONDS = 600


def _get(path):
    '''GET from the PluralKit API. None if not found or the API is unreachable.'''
    try:
        response = _session.get(API + path, timeout=5)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None
    return response.json()


async def has_system(user_id):
    '''True if this account has a PluralKit system, so its messages may be proxied.'''
    cached = _system_cache.get(user_id)
    if cached and cached[1] > time.monotonic():
        return cached[0]
    try:
        response = await asyncio.to_thread(
            _session.get, '{0}/systems/{1}'.format(API, user_id), timeout=5)
        found = response.status_code != 404
    except requests.RequestException:
        found = True  # can't tell, so wait to be safe: it only costs a short delay
    _system_cache[user_id] = (found, time.monotonic() + SYSTEM_CACHE_SECONDS)
    return found


async def was_proxied(message):
    '''Give PluralKit time to proxy the message; True if it did (the original is gone).
    Checks every second, so a quick proxy is spotted quickly.'''
    grace = PROXY_GRACE_KNOWN if is_known(message.author.id) else PROXY_GRACE
    while True:
        age = (discord.utils.utcnow() - message.created_at).total_seconds()
        await asyncio.sleep(max(0.0, min(1.0, grace - age)))
        try:
            await message.channel.fetch_message(message.id)
        except discord.NotFound:
            return True
        if age + 1.0 >= grace:
            return False


async def lookup_message(message_id, attempts=4):
    '''PluralKit's record of a proxied message, or None if it isn't one.

    It includes 'sender' (the real account's id) and 'member' (name, avatar).
    PluralKit saves the record just after posting, so try a few times.
    '''
    for attempt in range(attempts):
        data = await asyncio.to_thread(_get, '/messages/{0}'.format(message_id))
        if data:
            return data
        if attempt < attempts - 1:
            await asyncio.sleep(1)
    return None




_fronter_cache = {}  # Discord user id -> (name or None, time the answer expires)
FRONTER_CACHE_SECONDS = 60


async def get_fronter(user_id):
    '''Name of the first member fronting, or None if nobody is or the system keeps it private.'''
    cached = _fronter_cache.get(user_id)
    if cached and cached[1] > time.monotonic():
        return cached[0]
    front = await asyncio.to_thread(_get, '/systems/{0}/fronters'.format(user_id)) or {}
    name = None
    for member in front.get('members') or []:
        name = member.get('display_name') or member.get('name')
        break
    _fronter_cache[user_id] = (name, time.monotonic() + FRONTER_CACHE_SECONDS)
    return name
