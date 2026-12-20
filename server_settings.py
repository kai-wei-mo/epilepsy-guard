'''
Flash limits and rank bypasses for each Discord server. Servers without their
own settings use the defaults in config.py (WCAG). Changes are saved to
server_settings.json, and every change is written to settings_log.txt.
'''
import json
import os
import threading
from datetime import datetime

import config

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(HERE, 'server_settings.json')
LOG_FILE = os.path.join(HERE, 'settings_log.txt')

_lock = threading.Lock()
SETTING_NAMES = ('changes_per_second', 'flashing_cells')


def defaults():
    return {'changes_per_second': config.changes_per_second,
            'flashing_cells': config.flashing_cells}


def _load():
    try:
        with open(SETTINGS_FILE, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _save(data):
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)


def _log(text):
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write('{0} {1}\n'.format(datetime.now().isoformat(timespec='seconds'), text))


def get(guild_id):
    '''Flash limits for a server. Direct messages (no server) use the defaults.'''
    settings = defaults()
    if guild_id is not None:
        stored = _load().get(str(guild_id), {})
        settings.update({name: stored[name] for name in SETTING_NAMES if name in stored})
    return settings


def set_value(guild_id, name, value, user_name, user_id):
    '''Change one flash limit for a server. Raises ValueError if out of bounds.'''
    if name not in SETTING_NAMES:
        raise ValueError('Unknown setting.')
    low, high = config.bounds[name]
    if not isinstance(value, int) or not low <= value <= high:
        raise ValueError('{0} must be between {1} and {2}.'.format(name, low, high))

    with _lock:
        data = _load()
        server = data.setdefault(str(guild_id), {})
        old = server.get(name, defaults()[name])
        server[name] = value
        _save(data)
        _log('server={0} user={1} ({2}) {3}: {4} -> {5}'.format(
            guild_id, user_name, user_id, name, old, value))
    return old


def get_bypass_roles(guild_id):
    '''Role IDs whose members post GIFs without a flash check.'''
    if guild_id is None:
        return []
    return list(_load().get(str(guild_id), {}).get('bypass_roles', []))


def change_bypass_role(guild_id, role_id, add, user_name, user_id):
    '''Add or remove a role from the bypass list. Returns the new list.'''
    with _lock:
        data = _load()
        server = data.setdefault(str(guild_id), {})
        roles = list(server.get('bypass_roles', []))
        if add and role_id not in roles:
            roles.append(role_id)
        elif not add and role_id in roles:
            roles.remove(role_id)
        server['bypass_roles'] = roles
        _save(data)
        _log('server={0} user={1} ({2}) bypass role {3} {4}'.format(
            guild_id, user_name, user_id, role_id, 'added' if add else 'removed'))
    return roles


def log_bypass_post(guild_id, user_name, user_id, url):
    '''Record a GIF that was posted without a flash check.'''
    with _lock:
        _log('BYPASS server={0} user={1} ({2}) posted {3}'.format(
            guild_id, user_name, user_id, url))


# Personal choices of each member (not per server), kept in user_settings.json.
USER_FILE = os.path.join(HERE, 'user_settings.json')


def _load_users():
    try:
        with open(USER_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def wants_reply_notifications(user_id):
    '''False if the member turned off notifications about replies to their GIF posts.'''
    return _load_users().get(str(user_id), {}).get('reply_notifications', True)


def set_reply_notifications(user_id, on):
    with _lock:
        data = _load_users()
        data.setdefault(str(user_id), {})['reply_notifications'] = on
        with open(USER_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
