import asyncio
import re
import time
import discord
from discord import app_commands
from discord.ext import commands
from main import isMalicious
from gif_links import findGifLinks, fetchGif, needsPreview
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
# Changing settings needs Manage Server, and it is checked in the code too.
guardset_group = app_commands.Group(name='guardset', description="View or change this server's flash limits",
                                    guild_only=True)
guardbypass_group = app_commands.Group(name='guardbypass', description='Ranks that skip the flash check',
                                       guild_only=True)


def _no_permission():
    return 'You need the Manage Server permission to change this.'


@guardset_group.command(name='view', description="Show this server's flash limits")
async def slash_view(interaction: discord.Interaction):
    current = server_settings.get(interaction.guild.id)
    await interaction.response.send_message(
        'Flash limits for this server:\n'
        '\u2022 changes per second (WCAG = 6, allowed 3\u201310): {0}\n'
        '\u2022 grid cells (WCAG = 16, allowed 8\u201316): {1}'.format(
            current['changes_per_second'], current['flashing_cells']))


@guardset_group.command(name='changes', description='Flashes per second allowed (WCAG = 6, range 3 to 10)')
async def slash_changes(interaction: discord.Interaction, value: app_commands.Range[int, 3, 10]):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(_no_permission(), ephemeral=True)
        return
    old = server_settings.set_value(interaction.guild.id, 'changes_per_second', value,
                                    interaction.user.display_name, interaction.user.id)
    await interaction.response.send_message('Changed changes per second from {0} to {1}.'.format(old, value))


@guardset_group.command(name='cells', description='Grid cells that must flash (WCAG = 16, range 8 to 16)')
async def slash_cells(interaction: discord.Interaction, value: app_commands.Range[int, 8, 16]):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(_no_permission(), ephemeral=True)
        return
    old = server_settings.set_value(interaction.guild.id, 'flashing_cells', value,
                                    interaction.user.display_name, interaction.user.id)
    await interaction.response.send_message('Changed grid cells from {0} to {1}.'.format(old, value))


@guardbypass_group.command(name='list', description='Show ranks that skip the flash check')
async def slash_bypass_list(interaction: discord.Interaction):
    ids = server_settings.get_bypass_roles(interaction.guild.id)
    names = [r.name for r in interaction.guild.roles if r.id in ids]
    await interaction.response.send_message('Ranks that skip the flash check: {0}'.format(
        ', '.join(names) if names else 'none'))


@guardbypass_group.command(name='add', description='Let members with this rank skip the flash check')
async def slash_bypass_add(interaction: discord.Interaction, role: discord.Role):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(_no_permission(), ephemeral=True)
        return
    server_settings.change_bypass_role(interaction.guild.id, role.id, True,
                                       interaction.user.display_name, interaction.user.id)
    await interaction.response.send_message('{0} added to the flash check bypass list.'.format(role.name))


@guardbypass_group.command(name='remove', description='Stop this rank skipping the flash check')
async def slash_bypass_remove(interaction: discord.Interaction, role: discord.Role):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(_no_permission(), ephemeral=True)
        return
    server_settings.change_bypass_role(interaction.guild.id, role.id, False,
                                       interaction.user.display_name, interaction.user.id)
    await interaction.response.send_message('{0} removed from the flash check bypass list.'.format(role.name))


client.tree.add_command(guardset_group)
client.tree.add_command(guardbypass_group)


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
        if not _can_reply(interaction):  # muted while the form was open
            await interaction.response.send_message(CANT_REPLY, ephemeral=True)
            return
        wait = await _slowmode_wait(interaction)
        if wait:
            await interaction.response.send_message(_slowmode_message(wait), ephemeral=True)
            return
        _last_reply[(interaction.user.id, interaction.channel.id)] = time.monotonic()
        name = _poster_name(self.post)
        replier = discord.utils.escape_markdown(self.name.value.strip() or interaction.user.display_name)
        quote = '> ' + self.text.value.replace('\n', '\n> ')

        if self.pluralkit_post:
            target = '**{0}**'.format(discord.utils.escape_markdown(name)) if name else 'this GIF post'
            mentions = discord.AllowedMentions.none()
        else:
            target = '<@{0}>'.format(self.user_id)
            mentions = discord.AllowedMentions(users=[discord.Object(self.user_id)],
                                               everyone=False, roles=False)
        reply = await interaction.channel.send('**{0}** replied to {1}:\n{2}'.format(replier, target, quote),
                                               reference=self.post, allowed_mentions=mentions)

        notified = ''
        if self.pluralkit_post:
            try:
                user = await client.fetch_user(self.user_id)
                await user.send('**{0}** replied to your GIF post{1}: {2}'.format(
                    replier, ' as **{0}**'.format(discord.utils.escape_markdown(name)) if name else '',
                    reply.jump_url))
                notified = ' They were sent a private notification.'
            except discord.HTTPException:
                notified = " They couldn't be notified privately (their DMs may be closed)."
        await interaction.response.send_message('Reply posted.' + notified, ephemeral=True)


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


async def notify_reply(message):
    '''Someone used Discord's own reply on a repost. Discord only pings the bot for that,
    so tell the GIF poster, the same way the Reply button does.'''
    try:
        post = message.reference.resolved
        if not isinstance(post, discord.Message):
            post = await message.channel.fetch_message(message.reference.message_id)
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
    link = message.jump_url
    if await pluralkit.uses_pluralkit(message.author.id) and await pluralkit.was_proxied(message):
        # PluralKit reposted the reply under a member's name: use that, never the account
        info = await pluralkit.lookup_message(message.id)
        if not info:
            return
        member = info.get('member') or {}
        replier = member.get('display_name') or member.get('name') or 'A PluralKit member'
        link = 'https://discord.com/channels/{0}/{1}/{2}'.format(info['guild'], info['channel'], info['id'])
    if message.author.id == poster_id:
        return  # replying to their own post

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

    if message.reference and not message.webhook_id:
        # runs alongside the GIF check, as it may wait for PluralKit
        task = asyncio.create_task(notify_reply(message))
        _background.add(task)
        task.add_done_callback(_background.discard)

    uploads = [a.proxy_url for a in message.attachments if a.filename.lower().endswith('.gif')] # proxy temporarily persists after deletion
    links = findGifLinks(message.content)
    if not uploads and not links:
        if message.webhook_id and message.guild:
            # learn who uses PluralKit from every proxied message, so they're protected later
            task = asyncio.create_task(pluralkit.learn_from(message))
            _background.add(task)
            task.add_done_callback(_background.discard)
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

    guild_id = message.guild.id if message.guild else None
    bypass_ids = server_settings.get_bypass_roles(guild_id)
    if any(role.id in bypass_ids for role in getattr(poster, 'roles', [])):
        # members with a bypass rank: leave the message alone, no check and no repost.
        # Each GIF is logged so you can review it.
        for url in uploads + links:
            server_settings.log_bypass_post(guild_id, message.author.display_name,
                                            poster_id, url)
        return

    previews = await getPreviews(message, [link for link in links if needsPreview(link)])
    settings = server_settings.get(guild_id)

    results = []
    for url in uploads + links:
        try:
            # run in a thread so the bot stays responsive during slow checks
            if url in links:
                gif_url, data = await asyncio.to_thread(fetchGif, url, previews.get(url))
            else:
                gif_url, data = url, url
            verdict = await asyncio.to_thread(isMalicious, data, settings)
            results.append((gif_url, verdict, False))
        except Exception as error:
            print('Could not check {0}: {1!r}'.format(url, error))
            results.append((None, None, False))

    # delete only after the checks: Discord removes attachment files with the message,
    # so the GIFs above must be downloaded first
    try:
        await message.delete()
    except discord.NotFound:
        # already deleted, by a user or by another copy of the bot, so don't repost it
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

    for source, (gif_url, malicious, bypassed) in zip(uploads + links, results):
        # every reply is a box with the same layout: who, heading, details
        if malicious is False:
            if source in links and (bypassed or 'tenor.com' in gif_url):
                # Tenor GIFs don't load inside a box, so post a hidden link instead
                label = ('\u26A0\uFE0F [GIF posted, not checked]' if bypassed
                         else '\u2705 [GIF checked]')
                note = '**{0}({1})**'.format(label, source)
                if name:
                    note += ' \u2022 ' + discord.utils.escape_markdown(name)
                await message.channel.send('\n'.join(filter(None, [note, quote])), view=view,
                                           allowed_mentions=discord.AllowedMentions.none())
                continue
            if bypassed:
                e = discord.Embed(title='\u26A0\uFE0F GIF posted, not checked (rank bypass)',
                                  description=quote, color=0xf1c40f)
            else:
                e = discord.Embed(title='\u2705 GIF checked', description=quote, color=0x77dd76)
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

        await message.channel.send(embed=e, view=view)


client.run(CLIENT_SECRET)