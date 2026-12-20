'''
Find GIF links in a message and download them, but only from known GIF hosts,
so nobody can make the bot's computer visit an arbitrary address.
'''
import html
import re
from io import BytesIO
from urllib.parse import urljoin, urlsplit

import requests
from PIL import Image

DOMAINS = ('tenor.com', 'giphy.com', 'gifer.com', 'imgur.com', 'klipy.com')
DISCORD_HOSTS = ('cdn.discordapp.com', 'media.discordapp.net')
MAX_BYTES = 25 * 1024 * 1024


def isAllowed(url):
    parts = urlsplit(url)
    host = parts.hostname or ''
    return parts.scheme == 'https' and (
        host in DISCORD_HOSTS
        or any(host == d or host.endswith('.' + d) for d in DOMAINS))


def isGifLink(url):
    if not isAllowed(url):
        return False
    parts = urlsplit(url)
    host, path = parts.hostname, parts.path.lower()
    if path.endswith(('.gif', '.gifv')):
        return True
    # Page links that don't end in .gif
    if host in ('tenor.com', 'www.tenor.com'):
        return '/view/' in path or path.endswith('gif')
    if host in ('giphy.com', 'www.giphy.com'):
        return path.startswith('/gifs/')
    if host in ('klipy.com', 'www.klipy.com'):
        return path.startswith('/gifs/')
    return False


def findGifLinks(text):
    links = re.findall(r'https://[^\s<>|]+', text)
    return [link for link in dict.fromkeys(links) if isGifLink(link)]


def download(url):
    for _ in range(5):
        if not isAllowed(url):
            raise ValueError('Link leads to a site that is not allowed.')
        with requests.get(url, stream=True, timeout=10, allow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers['location'])
                continue
            response.raise_for_status()
            data = b''
            for chunk in response.iter_content(65536):
                data += chunk
                if len(data) > MAX_BYTES:
                    raise ValueError('File is too large to check.')
            return data
    raise ValueError('Too many redirects.')


def needsPreview(url):
    # Klipy refuses automated visits to its pages, so use Discord's preview
    return urlsplit(url).hostname in ('klipy.com', 'www.klipy.com')


def fetchGif(url, preview=None):
    '''Return (direct_gif_url, gif_bytes) for a direct or page link.'''
    if needsPreview(url):
        if not preview:
            raise ValueError('Discord gave no preview for this link.')
        data = download(preview)
        # a still picture says nothing about flashing, so insist on animation
        if not getattr(Image.open(BytesIO(data)), 'is_animated', False):
            raise ValueError('Preview is not animated.')
        return preview, data

    parts = urlsplit(url)
    host = parts.hostname

    if host in ('giphy.com', 'www.giphy.com'):
        gif_id = parts.path.rstrip('/').split('/')[-1].split('-')[-1]
        url = 'https://i.giphy.com/{0}.gif'.format(gif_id)
    elif host == 'i.imgur.com' and url.endswith('.gifv'):
        url = url[:-1]

    data = download(url)

    if host in ('tenor.com', 'www.tenor.com'):
        # The page names its GIF in the og:image tag
        match = re.search(rb'property="og:image"\s+content="([^"]+)"', data)
        if match:
            url = html.unescape(match.group(1).decode())
            data = download(url)

    if not data.startswith((b'GIF87a', b'GIF89a')):
        raise ValueError('Link did not give a GIF.')
    return url, data
