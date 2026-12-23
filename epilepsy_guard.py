import asyncio
import re
from io import BytesIO
import time
import discord
from discord import app_commands
from discord.ext import commands
from main import isMalicious
from urllib.parse import urlsplit
from gif_links import findGifLinks, fetchGif, needsPreview, DISCORD_HOSTS
import server_settings
import pluralkit
from secret import CLIENT_SECRET

intents = discord.Intents.default()
intents.message_content = True  # needed to see attachments

client = commands.Bot(command_prefix = '.', intents=intents)

@client.event
async def on_ready():
    print('Logged in as {0.user}.'.format(client))
    # copy the slash commands to each server, so they appear straight away
    for guild in client.guilds:
        client.tree.copy_global_to(guild=guild)
        await client.tree.sync(guild=guild)
    print("Epilepsy Guard is online.")

@client.event
async def on_command_error(ctx, error):
    # messages that just start with "." (like "...no,") aren't commands: ignore them quietly
    if isinstance(error, commands.CommandNotFound):
        return
    raise error


async def refreshDiscordLinks(links):
    '''Fresh, signed copies of Discord file links.

    Discord file links only work with a signature on the end (?ex=...&is=...&hm=...),
    which runs out after about a day. Links pasted without it, or with an old one,
    give 404 to everyone but Discord's own app, so ask Discord for a working copy.'''
    old = [link for link in links if urlsplit(link).hostname in DISCORD_HOSTS]
    if not old:
        return {}
    try:
        answer = await client.http.request(discord.http.Route('POST', '/attachments/refresh-urls'),
                                           json={'attachment_urls': old})
    except discord.HTTPException as error:
        print('Could not refresh Discord links: {0!r}'.format(error))
        return {}
    return {pair['original']: pair['refreshed'] for pair in answer.get('refreshed_urls', [])}


async def getPreviews(message, links):
    '''Map each link to the animated preview Discord made for it.'''
    previews = {}
    for attempt in range(6):
        for embed in message.embeds:
            if embed.url in links and embed.thumbnail.url:
                previews[embed.url] = embed.thumbnail.url
        if len(previews) == len(links) or attempt == 5:
            break
        # Discord adds previews shortly after the message is posted
        await asyncio.sleep(1)
        message = await message.channel.fetch_message(message.id)
    return previews

# Slash commands: they show up when you type / in Discord.
# Every answer is a coloured box, matching the bot's GIF reposts.
GOOD, BAD, WARN, INFO = 0x77dd76, 0xff6962, 0xf1c40f, 0x5865f2


def _box(title, text=None, colour=INFO):
    e = discord.Embed(title=title, description=text, color=colour)
    e.set_footer(text='Epilepsy Guard \u2022 /guard help')
    return e


def _limit_fields(e, settings):
    '''The two flash limits as side-by-side boxes, with the WCAG guideline for comparison.'''
    changes, cells = settings['changes_per_second'], settings['flashing_cells']
    e.add_field(name='\u26A1 Flash speed', value='**{0}** changes a second\n({1:g} flashes)'.format(
        changes, changes / 2))
    e.add_field(name='\U0001F532 Flash area', value='**{0}** of 64 sections\n({1:g}% of the picture)'.format(
        cells, cells / 64 * 100))
    e.add_field(name='\U0001F4CF WCAG guideline', value='6 changes a second\n16 sections (25%)')
    return e


# Moderator commands: Discord only shows them to members with Manage Server.
# (Server owners can change who sees them in Server Settings > Integrations.)
# Changing settings needs Manage Server, and it is checked in the code too.
MODERATORS = discord.Permissions(manage_guild=True)
guardset_group = app_commands.Group(name='guardset', description="View or change this server's flash limits",
                                    guild_only=True, default_permissions=MODERATORS)
guardbypass_group = app_commands.Group(name='guardbypass', description='Ranks that skip the flash check',
                                       guild_only=True, default_permissions=MODERATORS)


async def _no_permission(interaction):
    await interaction.response.send_message(embed=_box(
        '\U0001F512 Moderators only', 'You need the **Manage Server** permission to change this.', BAD),
        ephemeral=True)


@guardset_group.command(name='view', description="Show this server's flash limits")
async def slash_view(interaction: discord.Interaction):
    e = _box('\u2699\uFE0F Flash limits for this server',
             'A GIF is removed when enough of the picture flashes faster than this. Lower numbers are stricter.\n'
             'Change them with `/guardset changes` (3\u201310) and `/guardset cells` (8\u201316).')
    await interaction.response.send_message(embed=_limit_fields(e, server_settings.get(interaction.guild.id)))


async def _changed(interaction, name, setting, value):
    if not interaction.user.guild_permissions.manage_guild:
        await _no_permission(interaction)
        return
    old = server_settings.set_value(interaction.guild.id, setting, value,
                                    interaction.user.display_name, interaction.user.id)
    stricter = value < old
    e = _box('\u2699\uFE0F {0} changed'.format(name),
             '**{0}** \u2192 **{1}**{2}'.format(old, value, '' if old == value else
                                                 ' (stricter)' if stricter else ' (less strict)'), GOOD)
    e.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
    await interaction.response.send_message(embed=_limit_fields(e, server_settings.get(interaction.guild.id)))


@guardset_group.command(name='changes', description='Flashes per second allowed (WCAG = 6, range 3 to 10)')
@app_commands.describe(value='Brightness changes a second allowed. Lower is stricter. WCAG = 6')
async def slash_changes(interaction: discord.Interaction, value: app_commands.Range[int, 3, 10]):
    await _changed(interaction, 'Flash speed', 'changes_per_second', value)


@guardset_group.command(name='cells', description='Grid cells that must flash (WCAG = 16, range 8 to 16)')
@app_commands.describe(value='Sections of 64 that must flash. Lower is stricter. WCAG = 16')
async def slash_cells(interaction: discord.Interaction, value: app_commands.Range[int, 8, 16]):
    await _changed(interaction, 'Flash area', 'flashing_cells', value)


def _bypass_box(guild, title, colour=INFO):
    ids = server_settings.get_bypass_roles(guild.id)
    roles = [r.mention for r in guild.roles if r.id in ids]  # mentions in a box don't ping
    return _box(title, 'Members with these ranks post GIFs **without a check**. Each one is logged.\n\n' +
                ('\n'.join('\u2022 ' + r for r in roles) if roles else '*No ranks yet.*'), colour)


@guardbypass_group.command(name='list', description='Show ranks that skip the flash check')
async def slash_bypass_list(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_bypass_box(interaction.guild, '\U0001F6E1\uFE0F Bypass ranks'))


async def _bypass_change(interaction, role, add):
    if not interaction.user.guild_permissions.manage_guild:
        await _no_permission(interaction)
        return
    server_settings.change_bypass_role(interaction.guild.id, role.id, add,
                                       interaction.user.display_name, interaction.user.id)
    e = _bypass_box(interaction.guild, '\U0001F6E1\uFE0F {0} {1} the bypass list'.format(
        role.name, 'added to' if add else 'removed from'), WARN if add else GOOD)
    e.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
    await interaction.response.send_message(embed=e)


@guardbypass_group.command(name='add', description='Let members with this rank skip the flash check')
async def slash_bypass_add(interaction: discord.Interaction, role: discord.Role):
    await _bypass_change(interaction, role, True)


@guardbypass_group.command(name='remove', description='Stop this rank skipping the flash check')
async def slash_bypass_remove(interaction: discord.Interaction, role: discord.Role):
    await _bypass_change(interaction, role, False)


client.tree.add_command(guardset_group)
client.tree.add_command(guardbypass_group)


# Member commands: anyone can use them, and only the person who asked sees the answer.
guard_group = app_commands.Group(name='guard', description='Epilepsy Guard: check GIFs and your reply settings')


@guard_group.command(name='help', description='What this bot does and how to use it')
async def slash_help(interaction: discord.Interaction):
    e = _box('\U0001F6E1\uFE0F Epilepsy Guard',
             'Every GIF posted here is checked for rapid flashing, to protect members with '
             'photosensitive epilepsy. Your message is replaced by the bot\'s post.')
    e.add_field(name='What you might see', inline=False, value=(
        '\u2705 **GIF checked**: safe, reposted for everyone.\n'
        '\u26D4 **Flashing GIF removed**: it flashed too fast. Please pick another.\n'
        "\u26A0\uFE0F **GIF removed**: it couldn't be checked, so it was removed to be safe."))
    e.add_field(name='Your commands', inline=False, value=(
        '`/guard check`: test a GIF before you post it\n'
        "`/guard limits`: this server's flash limits\n"
        '`/guard replies`: turn reply notifications on or off'))
    e.add_field(name='Replying to a GIF post', inline=False, value=(
        "Use the \u21A9\uFE0F **Reply** button under the bot's post, or Discord's own Reply on it. "
        'The poster is notified either way.'))
    e.add_field(name='PluralKit', inline=False, value='Supported: your member name is shown, never your account.')
    await interaction.response.send_message(embed=e, ephemeral=True)


@guard_group.command(name='limits', description="This server's flash limits")
@app_commands.guild_only()
async def slash_limits(interaction: discord.Interaction):
    e = _box('\u2699\uFE0F Flash limits here',
             'A GIF is removed when enough of the picture flashes faster than this.')
    await interaction.response.send_message(embed=_limit_fields(e, server_settings.get(interaction.guild.id)),
                                            ephemeral=True)


@guard_group.command(name='check', description='Test a GIF before posting it (only you see the result)')
@app_commands.describe(gif='A GIF file to test', link='Or a GIF link (Tenor, GIPHY, Imgur, gifer, Discord)')
@app_commands.checks.cooldown(1, 10)  # checks take a lot of work, so one every 10 seconds each
async def slash_check(interaction: discord.Interaction, gif: discord.Attachment = None, link: str = None):
    if (gif is None) == (link is None):
        await interaction.response.send_message(embed=_box(
            '\U0001F50D Nothing to check', 'Add **either** a GIF file **or** a link.', WARN), ephemeral=True)
        return
    # checking can take longer than Discord's 3 seconds, so say we're working on it
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        if gif is not None:
            if gif.size > 25 * 1024 * 1024:
                raise ValueError('That file is over 25 MB.')
            data = await gif.read()
            if not data.startswith((b'GIF87a', b'GIF89a')):
                raise ValueError("That file isn't a GIF.")
        else:
            found = findGifLinks(link.strip())
            if not found:
                raise ValueError("That isn't a link from a GIF site the bot can check.")
            if needsPreview(found[0]):
                raise ValueError("Klipy blocks the bot, so Klipy links are only checked when posted.")
            fresh = await refreshDiscordLinks(found[:1])
            _, data = await asyncio.to_thread(fetchGif, fresh.get(found[0], found[0]))
        settings = server_settings.get(interaction.guild.id if interaction.guild else None)
        malicious = await asyncio.to_thread(isMalicious, data, settings)
    except Exception as error:
        reason = str(error) if isinstance(error, ValueError) else 'It failed to download.'
        await interaction.followup.send(embed=_box(
            "\u26A0\uFE0F Couldn't check this GIF",
            '{0}\nIf you post it, it may be removed to be safe.'.format(reason), WARN), ephemeral=True)
        return
    if malicious:
        await interaction.followup.send(embed=_box(
            '\u26D4 This GIF flashes too fast',
            'It would be removed if posted. Please choose a different one.', BAD), ephemeral=True)
    else:
        await interaction.followup.send(embed=_box(
            '\u2705 Safe to post',
            "No dangerous flashing found with this server's limits. It will be reposted as checked.", GOOD),
            ephemeral=True)


@guard_group.command(name='replies', description='Turn notifications about replies to your GIF posts on or off')
@app_commands.describe(notifications='on: get an @mention or DM when someone replies. off: no notifications.')
@app_commands.choices(notifications=[app_commands.Choice(name='on', value='on'),
                                     app_commands.Choice(name='off', value='off')])
async def slash_replies(interaction: discord.Interaction, notifications: app_commands.Choice[str]):
    on = notifications.value == 'on'
    server_settings.set_reply_notifications(interaction.user.id, on)
    if on:
        e = _box('\U0001F514 Reply notifications on',
                 "You'll get an @mention (or a DM, for PluralKit posts) when someone replies to your GIF posts.",
                 GOOD)
    else:
        e = _box('\U0001F515 Reply notifications off',
                 "People can still reply to your GIF posts, but you won't be pinged or messaged.\n"
                 'This covers every server. Turn them back on with `/guard replies on`.', INFO)
    await interaction.response.send_message(embed=e, ephemeral=True)


@slash_check.error
async def slash_check_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.CommandOnCooldown):
        await interaction.response.send_message(embed=_box(
            '\u23F3 One moment', 'Please wait {0:.0f} seconds before checking another GIF.'.format(
                error.retry_after + 0.5), WARN), ephemeral=True)
    else:
        raise error


client.tree.add_command(guard_group)


# Reply button on the bot's reposts. The original message is gone, so Discord's own
# reply can't reach the poster; this button replies to them instead.
# For PluralKit posts the poster is notified by DM, so their account is never shown
# in the channel: only the member name they posted as.
def _poster_name(post):
    '''The name shown on a repost (the PluralKit member name for proxied posts).'''
    if post.embeds and post.embeds[0].author and post.embeds[0].author.name:
        return post.embeds[0].author.name
    return None


def _can_reply(interaction):
    '''False for anyone muted: timed out, or not allowed to send messages in this channel.
    The button posts as the bot, so without this a muted member could still talk through it.'''
    user = interaction.user
    if isinstance(user, discord.Member) and user.is_timed_out():
        return False
    perms = interaction.permissions
    in_thread = isinstance(interaction.channel, discord.Thread)
    return perms.send_messages_in_threads if in_thread else perms.send_messages


CANT_REPLY = "You can't send messages here right now, so you can't reply."

_last_reply = {}  # (user id, channel id) -> when they last replied with the button


async def _slowmode_wait(interaction):
    '''Seconds left before this user may reply again, following the channel's slowmode.
    The bot isn't held to slowmode, so the button has to apply it.'''
    channel = interaction.channel
    if not hasattr(channel, 'slowmode_delay'):
        # threads and forum posts the bot hasn't seen yet arrive without their settings
        try:
            channel = await client.fetch_channel(interaction.channel_id)
        except discord.HTTPException:
            pass
    delay = getattr(channel, 'slowmode_delay', 0) or 0
    perms = interaction.permissions
    if not delay or perms.manage_messages or perms.manage_channels:
        return 0  # staff skip slowmode in Discord too
    last = _last_reply.get((interaction.user.id, interaction.channel.id))
    if last is None:
        return 0
    return max(0, delay - (time.monotonic() - last))


def _slowmode_message(wait):
    return 'This channel has slowmode. You can reply again in {0} seconds.'.format(int(wait) + 1)


class ReplyModal(discord.ui.Modal, title='Reply to this GIF post'):
    text = discord.ui.TextInput(label='Your reply', style=discord.TextStyle.paragraph, max_length=1500)

    def __init__(self, user_id, pluralkit_post, post, name_default=None):
        super().__init__()
        self.user_id = user_id
        self.pluralkit_post = pluralkit_post
        self.post = post
        # Everyone gives the name to reply as, filled in for them. PluralKit users can
        # put their member name here, so their account is never shown.
        self.name = discord.ui.TextInput(label='Name to reply as', max_length=80,
                                         required=True, default=name_default)
        self.remove_item(self.text)
        self.add_item(self.name)
        self.add_item(self.text)

    async def on_submit(self, interaction: discord.Interaction):
        # Discord needs an answer within 3 seconds, and posting plus DMing the poster can take
        # longer, so answer now ("thinking", seen only by the replier) and follow up after.
        await interaction.response.defer(ephemeral=True, thinking=True)
        if not _can_reply(interaction):  # muted while the form was open
            await interaction.followup.send(CANT_REPLY, ephemeral=True)
            return
        wait = await _slowmode_wait(interaction)
        if wait:
            await interaction.followup.send(_slowmode_message(wait), ephemeral=True)
            return
        _last_reply[(interaction.user.id, interaction.channel.id)] = time.monotonic()
        name = _poster_name(self.post)
        replier = discord.utils.escape_markdown(self.name.value.strip() or interaction.user.display_name)
        quote = '> ' + self.text.value.replace('\n', '\n> ')

        notify = server_settings.wants_reply_notifications(self.user_id)
        if self.pluralkit_post:
            target = '**{0}**'.format(discord.utils.escape_markdown(name)) if name else 'this GIF post'
            mentions = discord.AllowedMentions.none()
        else:
            # shows their name either way; only pings if they want notifications
            target = '<@{0}>'.format(self.user_id)
            mentions = (discord.AllowedMentions(users=[discord.Object(self.user_id)], everyone=False, roles=False)
                        if notify else discord.AllowedMentions.none())
        reply = await interaction.channel.send('**{0}** replied to {1}:\n{2}'.format(replier, target, quote),
                                               reference=self.post, allowed_mentions=mentions)

        notified = ''
        if not notify:
            notified = ' They have reply notifications turned off.'
        elif self.pluralkit_post:
            try:
                user = await client.fetch_user(self.user_id)
                await user.send('**{0}** replied to your GIF post{1}: {2}'.format(
                    replier, ' as **{0}**'.format(discord.utils.escape_markdown(name)) if name else '',
                    reply.jump_url))
                notified = ' They were sent a private notification.'
            except discord.HTTPException:
                notified = " They couldn't be notified privately (their DMs may be closed)."
        await interaction.followup.send('Reply posted.' + notified, ephemeral=True)


class ReplyButton(discord.ui.DynamicItem[discord.ui.Button], template=r'eg-reply:(?P<user>\d+):(?P<pk>[01])'):
    '''Who to reply to is kept in the button's id, so it still works after a restart.'''

    def __init__(self, user_id, pluralkit_post):
        super().__init__(discord.ui.Button(
            label='Reply', emoji='\u21A9\uFE0F', style=discord.ButtonStyle.secondary,
            custom_id='eg-reply:{0}:{1}'.format(user_id, int(pluralkit_post))))
        self.user_id = user_id
        self.pluralkit_post = pluralkit_post

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match['user']), match['pk'] == '1')

    async def callback(self, interaction: discord.Interaction):
        if not _can_reply(interaction):
            await interaction.response.send_message(CANT_REPLY, ephemeral=True)
            return
        wait = await _slowmode_wait(interaction)
        if wait:
            await interaction.response.send_message(_slowmode_message(wait), ephemeral=True)
            return
        # The name box is filled in for everyone: with their server name, or for PluralKit
        # users with whoever is fronting (if public), never their account name.
        # The bot posts these replies itself, so PluralKit can't proxy them.
        # Discord drops the click unless the form opens within 3 seconds, so PluralKit gets
        # 1.5 seconds. If it's slower, leave the box empty rather than risk the account name.
        async def default_name():
            # accounts on the learned list answer instantly, without asking PluralKit
            if await pluralkit.uses_pluralkit(interaction.user.id):
                return await pluralkit.get_fronter(interaction.user.id)
            return interaction.user.display_name
        try:
            # shield: if it's too slow, the lookup still finishes and is saved for the next click
            name = await asyncio.wait_for(asyncio.shield(default_name()), timeout=1.5)
        except asyncio.TimeoutError:
            name = None
        await interaction.response.send_modal(ReplyModal(
            self.user_id, self.pluralkit_post, interaction.message, name_default=name))


client.add_dynamic_items(ReplyButton)


_background = set()  # keeps reply tasks alive until they finish


def _in_background(coroutine):
    task = asyncio.create_task(coroutine)
    _background.add(task)
    task.add_done_callback(_background.discard)


def _replied_to(message, pk):
    '''The message this one replies to, or None, so the repost can reply to it too.

    PluralKit's copies can't be real replies: PluralKit adds a box with a link instead.'''
    if message.type == discord.MessageType.reply and message.reference:
        return message.reference
    if pk:
        for embed in message.embeds:
            if not (embed.author.name or '').endswith('\u2004\u21a9\ufe0f'):
                continue
            match = re.search(r'/channels/\d+/(\d+)/(\d+)', embed.description or '')
            if match and int(match[1]) == message.channel.id:
                return discord.MessageReference(message_id=int(match[2]), channel_id=int(match[1]))
    return None


async def notify_reply(message, reference, link=None, replier_id=None):
    '''Someone replied to a repost. Discord only pings the bot for that,
    so tell the GIF poster, the same way the Reply button does.

    link is given when the reply has already been dealt with (a reposted GIF),
    otherwise the message itself is linked, after giving PluralKit time to proxy it.'''
    try:
        post = reference.resolved
        if not isinstance(post, discord.Message):
            post = await message.channel.fetch_message(reference.message_id)
    except discord.HTTPException:
        return
    if post.author != client.user:
        return
    target = None
    for row in post.components:
        for child in getattr(row, 'children', []):
            match = re.fullmatch(r'eg-reply:(\d+):([01])', getattr(child, 'custom_id', None) or '')
            if match:
                target = int(match[1]), match[2] == '1'
    if target is None:
        return
    poster_id, pluralkit_post = target

    # a known PluralKit user's account name is never shown, even if they didn't proxy
    replier = 'Someone' if pluralkit.is_known(message.author.id) else message.author.display_name
    if link is None and await pluralkit.uses_pluralkit(message.author.id) \
            and await pluralkit.was_proxied(message):
        # PluralKit reposted the reply under a member's name: use that, never the account
        info = await pluralkit.lookup_message(message.id)
        if not info:
            return
        member = info.get('member') or {}
        replier = member.get('display_name') or member.get('name') or 'A PluralKit member'
        link = 'https://discord.com/channels/{0}/{1}/{2}'.format(info['guild'], info['channel'], info['id'])
    if (replier_id or message.author.id) == poster_id:
        return  # replying to their own post
    if not server_settings.wants_reply_notifications(poster_id):
        return  # they turned notifications off with /guard replies

    link = link or message.jump_url
    replier = discord.utils.escape_markdown(replier)
    if pluralkit_post:
        name = _poster_name(post)
        try:
            user = await client.fetch_user(poster_id)
            await user.send('**{0}** replied to your GIF post{1}: {2}'.format(
                replier, ' as **{0}**'.format(discord.utils.escape_markdown(name)) if name else '', link))
        except discord.HTTPException:
            pass
    else:
        await message.channel.send('<@{0}>, **{1}** replied to your GIF post: {2}'.format(poster_id, replier, link),
                                   allowed_mentions=discord.AllowedMentions(users=[discord.Object(poster_id)]))


def _reply_view(user_id, pluralkit_post):
    if user_id is None:
        return discord.utils.MISSING
    view = discord.ui.View(timeout=None)
    view.add_item(ReplyButton(user_id, pluralkit_post))
    return view


@client.command(name='guardset')
async def guardset(ctx, setting: str = None, value: int = None):
    '''View or change this server's flash limits. Changing them needs Manage Server.'''
    if ctx.guild is None:
        await ctx.send('These settings only apply inside a server.')
        return

    if setting is None:
        current = server_settings.get(ctx.guild.id)
        await ctx.send(
            'Flash limits for this server:\n'
            '\u2022 `changes` (per second, WCAG = 6, allowed 3\u201310): {0}\n'
            '\u2022 `cells` (grid cells, WCAG = 16, allowed 8\u201316): {1}\n'
            'Change with `.guardset changes <number>` or `.guardset cells <number>`.'.format(
                current['changes_per_second'], current['flashing_cells']))
        return

    if not ctx.author.guild_permissions.manage_guild:
        await ctx.send('You need the Manage Server permission to change this.')
        return

    names = {'changes': 'changes_per_second', 'cells': 'flashing_cells'}
    if setting.lower() not in names or value is None:
        await ctx.send('Use `.guardset changes <number>` or `.guardset cells <number>`.')
        return

    try:
        old = server_settings.set_value(ctx.guild.id, names[setting.lower()], value,
                                        ctx.author.display_name, ctx.author.id)
    except ValueError as error:
        await ctx.send(str(error))
        return
    await ctx.send('Changed `{0}` from {1} to {2}.'.format(names[setting.lower()], old, value))


@client.command(name='guardbypass')
async def guardbypass(ctx, action: str = None, role: discord.Role = None):
    '''Show, add or remove ranks whose members skip the flash check.'''
    if ctx.guild is None:
        await ctx.send('These settings only apply inside a server.')
        return

    if action is None or action.lower() == 'list':
        ids = server_settings.get_bypass_roles(ctx.guild.id)
        names = [r.name for r in ctx.guild.roles if r.id in ids]
        await ctx.send('Ranks that skip the flash check: {0}'.format(
            ', '.join(names) if names else 'none'))
        return

    if not ctx.author.guild_permissions.manage_guild:
        await ctx.send('You need the Manage Server permission to change this.')
        return

    if action.lower() not in ('add', 'remove') or role is None:
        await ctx.send('Use `.guardbypass add <rank>`, `.guardbypass remove <rank>` or `.guardbypass list`.')
        return

    server_settings.change_bypass_role(ctx.guild.id, role.id, action.lower() == 'add',
                                       ctx.author.display_name, ctx.author.id)
    await ctx.send('{0} {1} the flash check bypass list.'.format(
        role.name, 'added to' if action.lower() == 'add' else 'removed from'))



@client.event
async def on_message(message):
    if message.author == client.user:
        return

    # the custom handler below means commands like .guardset need this call
    await client.process_commands(message)

    upload_files = {a.proxy_url: a for a in message.attachments if a.filename.lower().endswith('.gif')}
    uploads = list(upload_files)
    links = findGifLinks(message.content)
    if not uploads and not links:
        if message.reference and not message.webhook_id:
            # runs in the background, as it may wait for PluralKit
            _in_background(notify_reply(message, message.reference))
        if message.webhook_id and message.guild:
            # learn who uses PluralKit from every proxied message, so they're protected later
            _in_background(pluralkit.learn_from(message))
        return

    # PluralKit (see pluralkit.py): the account that really posted, and whether it was proxied
    pk = None
    poster = message.author
    if message.webhook_id:
        pk = await pluralkit.lookup_message(message.id)
        pluralkit.note_webhook(message.webhook_id, pk)
        poster = None  # an ordinary webhook has no account behind it
        if pk and message.guild:
            sender_id = int(pk['sender'])
            poster = message.guild.get_member(sender_id)
            if poster is None:
                try:
                    poster = await message.guild.fetch_member(sender_id)
                except discord.HTTPException:
                    poster = discord.Object(sender_id)
    elif message.guild and await pluralkit.uses_pluralkit(message.author.id):
        if await pluralkit.was_proxied(message):
            # PluralKit replaced it with a copy under the member's name; that copy gets checked.
            # Handling this one would show the account's name instead.
            return
    poster_id = poster.id if poster else None

    reference = _replied_to(message, pk)

    def tell_poster(link):
        # a GIF can itself be a reply to a repost, so that poster hears about it too
        if reference:
            _in_background(notify_reply(message, reference, link, poster_id))

    guild_id = message.guild.id if message.guild else None
    bypass_ids = server_settings.get_bypass_roles(guild_id)
    if any(role.id in bypass_ids for role in getattr(poster, 'roles', [])):
        # members with a bypass rank: leave the message alone, no check and no repost.
        # Each GIF is logged so you can review it.
        for url in uploads + links:
            server_settings.log_bypass_post(guild_id, message.author.display_name,
                                            poster_id, url)
        tell_poster(message.jump_url)
        return

    previews = await getPreviews(message, [link for link in links if needsPreview(link)])
    fresh = await refreshDiscordLinks(links)
    settings = server_settings.get(guild_id)

    results = []
    for url in uploads + links:
        try:
            # run in a thread so the bot stays responsive during slow checks
            if url in links:
                gif_url, data = await asyncio.to_thread(fetchGif, fresh.get(url, url), previews.get(url))
            else:
                # read the file now: Discord deletes it along with the message
                gif_url, data = url, await upload_files[url].read()
            verdict = await asyncio.to_thread(isMalicious, data, settings)
            results.append((gif_url, verdict, False, data))
        except Exception as error:
            print('Could not check {0}: {1!r}'.format(url, error))
            results.append((None, None, False, None))

    # delete only after the checks: Discord removes attachment files with the message,
    # so the GIFs above must be downloaded first
    try:
        await message.delete()
    except discord.NotFound:
        # already deleted, by a user or by another copy of the bot, so don't repost it
        return
    except discord.Forbidden:
        # without Manage Messages the original stays up, so reposting would only duplicate it
        print('Cannot delete a message in #{0} ({1}): the bot needs the Manage Messages '
              'permission there.'.format(getattr(message.channel, 'name', message.channel.id),
                                         message.guild.name if message.guild else 'DM'))
        try:
            await message.reply('I checked this GIF but cannot remove it: I need the '
                                '**Manage Messages** permission in this channel.',
                                mention_author=False)
        except discord.HTTPException:
            pass
        tell_poster(message.jump_url)
        return

    # the reply shows safe GIFs itself, and unsafe links must never be reposted
    text = message.content
    for link in links:
        text = text.replace(link, '')
    # <> stops Discord previewing other links, which have not been checked
    text = re.sub(r'<?(https?://[^\s<>]+)>?', r'<\1>', text.strip())

    # for a PluralKit post this is the member's name, not the account's.
    # A known PluralKit user's own account is never shown: no name, no avatar.
    hide_account = not message.webhook_id and pluralkit.is_known(message.author.id)
    name = None if hide_account else message.author.display_name
    # replies to a hidden account go by DM, like PluralKit posts, so no @ shows the account
    view = _reply_view(poster_id, pk is not None or hide_account)
    quote = '> ' + text[:1500].replace('\n', '\n> ') if text else ''

    # if the GIF was sent as a reply, the repost replies to the same message
    reply_to, ping = None, False
    if reference:
        reply_to = discord.MessageReference(message_id=reference.message_id, channel_id=message.channel.id,
                                            fail_if_not_exists=False)  # still post if it's gone
        # ping only if their reply did: deleting it takes the first ping away
        target = reference.resolved
        ping = isinstance(target, discord.Message) and target.author in message.mentions
    first_post = None

    size_limit = message.guild.filesize_limit if message.guild else 10 * 1024 * 1024
    for source, (gif_url, malicious, bypassed, data) in zip(uploads + links, results):
        # every reply is a box with the same layout: who, heading, details
        file = discord.utils.MISSING
        mentions = discord.AllowedMentions(everyone=False, users=False, roles=False,
                                           replied_user=ping and first_post is None)
        if malicious is False:
            if source in links and (bypassed or 'tenor.com' in gif_url):
                # Tenor GIFs don't load inside a box, so post a hidden link instead
                label = ('\u26A0\uFE0F [GIF posted, not checked]' if bypassed
                         else '\u2705 [GIF checked]')
                note = '**{0}({1})**'.format(label, source)
                if name:
                    note += ' \u2022 ' + discord.utils.escape_markdown(name)
                sent = await message.channel.send('\n'.join(filter(None, [note, quote])), view=view,
                                                  reference=reply_to, allowed_mentions=mentions)
                first_post = first_post or sent
                continue
            if bypassed:
                e = discord.Embed(title='\u26A0\uFE0F GIF posted, not checked (rank bypass)',
                                  description=quote, color=0xf1c40f)
            else:
                e = discord.Embed(title='\u2705 GIF checked', description=quote, color=0x77dd76)
            on_discord = source in upload_files or urlsplit(gif_url).hostname in DISCORD_HOSTS
            if on_discord and data and len(data) <= size_limit:
                # A Discord file disappears when its message is deleted (and its link stops
                # working after a day), so attach the bot's own copy of the checked GIF.
                file = discord.File(BytesIO(data), filename='checked.gif')
                e.set_image(url='attachment://checked.gif')
            else:
                e.set_image(url=gif_url)
        else:
            if malicious:
                title = '\u26D4 Flashing GIF removed'
                details = ('It had rapid flashing, so it was taken down to keep everyone safe. '
                           'Please choose an alternative GIF that has less flashing imagery.')
            else:
                title = '\u26A0\uFE0F GIF removed'
                details = ("It couldn't be checked, so it was taken down to be safe. "
                           'Please choose an alternative GIF.')
            e = discord.Embed(title=title, description='\n'.join(filter(None, [details, quote])),
                              color=0xff6962)
        if name:
            e.set_author(name=name, icon_url=message.author.display_avatar.url)

        sent = await message.channel.send(embed=e, view=view, file=file,
                                          reference=reply_to, allowed_mentions=mentions)
        first_post = first_post or sent

    if first_post:
        tell_poster(first_post.jump_url)


client.run(CLIENT_SECRET)