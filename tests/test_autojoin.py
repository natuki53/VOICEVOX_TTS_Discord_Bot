from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord
from discord import app_commands
import config
from cogs.voice import IDLE_DISCONNECT_SECONDS, VoiceCog
from services.state_store import _snapshot_runtime_state


class AutoJoinTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild = NS(id=100, voice_client=None, me=object())
        self.vc = NS(is_connected=lambda: True)
        self.channel = Mock(spec=discord.VoiceChannel)
        self.channel.id = 200
        self.channel.guild = self.guild
        self.channel.connect = AsyncMock(return_value=self.vc)
        self.channel.permissions_for.return_value = NS(view_channel=True, connect=True, speak=True)
        self.cog = VoiceCog(NS(user=object(), voice_clients=[]))
        self.cog._get_connected_vc = Mock(return_value=None)
        self.cog._get_bot_voice_channel = Mock(return_value=None)
        self.cog._persist_runtime_state = Mock()
        self.cog._has_human_member = Mock(return_value=True)
        self.cog._speak = AsyncMock()
        self.cog._schedule_idle_disconnect = Mock()
        self.member = NS(guild=self.guild, bot=False, voice=NS(channel=self.channel))
        self.before = NS(channel=None)
        self.after = NS(channel=self.channel)
        self.maps = patch.multiple(config, AUTO_JOIN_VC_MAP={}, TTS_CHANNEL_MAP={})
        self.maps.start()
        self.addCleanup(self.maps.stop)

    async def test_off_or_different_room_never_connects(self):
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        config.AUTO_JOIN_VC_MAP[self.guild.id] = self.channel.id + 1
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        self.channel.connect.assert_not_awaited()

    async def test_on_joins_once_and_reads_only_that_channel_chat(self):
        config.AUTO_JOIN_VC_MAP[self.guild.id] = self.channel.id
        async def connect(**_):
            self.vc.channel = self.channel
            self.cog._get_connected_vc.return_value = self.vc
            return self.vc
        self.channel.connect.side_effect = connect
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        await self.cog.on_voice_state_update(self.member, self.after, self.after)
        self.channel.connect.assert_awaited_once_with(timeout=15.0, reconnect=True, self_deaf=True)
        self.assertEqual(config.TTS_CHANNEL_MAP, {self.guild.id: self.channel.id})
        self.assertEqual(_snapshot_runtime_state()["auto_join_vc_map"], {"100": 200})
        self.assertEqual(IDLE_DISCONNECT_SECONDS, 30)

    async def test_bot_mute_changes_and_stale_voice_event_never_trigger(self):
        config.AUTO_JOIN_VC_MAP[self.guild.id] = self.channel.id
        self.member.bot = True
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        self.member.bot = False
        await self.cog.on_voice_state_update(self.member, self.after, self.after)
        self.member.voice.channel = None
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        self.channel.connect.assert_not_awaited()

    async def test_does_not_move_bot_or_join_without_permission(self):
        config.AUTO_JOIN_VC_MAP[self.guild.id] = self.channel.id
        self.cog._get_bot_voice_channel.return_value = NS(id=999)
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        self.cog._get_bot_voice_channel.return_value = None
        self.channel.permissions_for.return_value.speak = False
        await self.cog.on_voice_state_update(self.member, self.before, self.after)
        self.channel.connect.assert_not_awaited()

    async def test_last_human_leaves_starts_countdown_without_speaking(self):
        self.vc.channel = self.channel
        self.cog._get_connected_vc.return_value = self.vc
        self.cog._has_human_member.return_value = False
        self.member.display_name = "test"
        await self.cog.on_voice_state_update(self.member, self.after, self.before)
        self.cog._schedule_idle_disconnect.assert_called_once_with(self.guild)
        self.cog._speak.assert_not_awaited()

    async def test_command_requires_manage_server_and_off_does_not_disconnect(self):
        cmd = VoiceCog.autojoin
        self.assertTrue(cmd.default_permissions.manage_guild)
        with self.assertRaises(app_commands.MissingPermissions):
            await cmd.checks[0](NS(permissions=discord.Permissions.none()))
        config.AUTO_JOIN_VC_MAP[self.guild.id] = self.channel.id
        config.TTS_CHANNEL_MAP[self.guild.id] = self.channel.id
        i = NS(user=self.member)
        self.cog._ensure_guild = AsyncMock(return_value=self.guild)
        self.cog._defer_once = AsyncMock(return_value=True)
        self.cog._send_notice = AsyncMock()
        await cmd.callback(self.cog, i, False, None)
        self.assertNotIn(self.guild.id, config.AUTO_JOIN_VC_MAP)
        self.assertEqual(config.TTS_CHANNEL_MAP[self.guild.id], self.channel.id)
