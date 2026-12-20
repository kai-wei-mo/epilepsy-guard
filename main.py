import requests

from extract import getDeltas
from flash import isFlashing
import config

def isMalicious(source, settings=None):
    # source is either a URL or the already downloaded bytes of a GIF
    # settings holds the flash limits for this server (see server_settings.py)
    settings = settings or {}
    data = source if isinstance(source, bytes) else requests.get(source, timeout=10).content
    if isFlashing(data, **settings):
        return True

    deltas = getDeltas(data)
    length = len(deltas)

    if length == 1:
        return deltas[0] >= config.limit

    if length == 2:
        return deltas[0] >= config.limit or deltas[1] >= config.limit

    for i in range(2, length):
        if deltas[i] + deltas[i - 1] + deltas[i - 2] > config.cumulative:
            return True

    return False

if __name__ == "__main__":
    url = 'https://i.gifer.com/7b7F.gif'
    isMalicious(url)