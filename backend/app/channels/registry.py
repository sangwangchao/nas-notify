from __future__ import annotations

from app.channels.bark import BarkChannel
from app.channels.base import BaseChannel, ChannelTypeMeta
from app.channels.custom_webhook import CustomWebhookChannel
from app.channels.dingtalk import DingTalkWebhookChannel
from app.channels.discord_slack import DiscordChannel, SlackChannel
from app.channels.feishu import FeishuWebhookChannel
from app.channels.ntfy_gotify import GotifyChannel, NtfyChannel
from app.channels.smtp import SMTPChannel
from app.channels.telegram import TelegramChannel
from app.channels.wechat_third import PushPlusChannel, ServerChanChannel, WxPusherChannel
from app.channels.wecom_app import WeComAppChannel
from app.channels.wecom_webhook import WeComWebhookChannel

_CHANNELS: dict[str, BaseChannel] = {}


def register_channel(provider: BaseChannel) -> None:
    _CHANNELS[provider.channel_type] = provider


def _register_defaults() -> None:
    for provider in [
        DingTalkWebhookChannel(),
        WeComWebhookChannel(),
        WeComAppChannel(),
        ServerChanChannel(),
        PushPlusChannel(),
        WxPusherChannel(),
        FeishuWebhookChannel(),
        CustomWebhookChannel(),
        SMTPChannel(),
        BarkChannel(),
        TelegramChannel(),
        NtfyChannel(),
        GotifyChannel(),
        DiscordChannel(),
        SlackChannel(),
    ]:
        register_channel(provider)


_register_defaults()


def get_channel_provider(channel_type: str) -> BaseChannel | None:
    return _CHANNELS.get(channel_type)


def list_channel_metas() -> list[ChannelTypeMeta]:
    return [p.get_meta() for p in _CHANNELS.values()]
