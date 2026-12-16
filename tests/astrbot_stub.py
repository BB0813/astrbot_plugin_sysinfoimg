"""Minimal stubs for the astrbot package so plugin modules can be imported."""
import sys
import types


def _mod(name):
    m = types.ModuleType(name)
    sys.modules[name] = m
    return m


class _Dummy:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, item):
        return _Dummy()

    def __call__(self, *a, **k):
        return _Dummy()


def install():
    astrbot = _mod("astrbot")
    api = _mod("astrbot.api")
    event = _mod("astrbot.api.event")
    star = _mod("astrbot.api.star")
    msg = _mod("astrbot.api.message_components")
    core = _mod("astrbot.core")
    core_src = _mod("astrbot.core.platform")
    core_umo = _mod("astrbot.core.platform.sources")
    core_umo2 = _mod("astrbot.core.platform.sources.unified_message_origin")

    class Image:
        def __init__(self, *a, **k):
            pass

        @classmethod
        def fromURL(cls, url):
            return cls(url)

        @classmethod
        def fromFileSystem(cls, path):
            return cls(path)

    class Plain:
        def __init__(self, text=""):
            self.text = text

    class AstrMessageEvent:
        pass

    class AstrBotConfig(dict):
        pass

    def register(*a, **k):
        def deco(cls):
            return cls
        return deco

    class Context:
        pass

    class Star:
        def __init__(self, context):
            self.context = context

    class filter:
        @staticmethod
        def command(*a, **k):
            def deco(fn):
                return fn
            return deco

        @staticmethod
        def regex(*a, **k):
            def deco(fn):
                return fn
            return deco

    class logger:
        @staticmethod
        def info(*a, **k):
            pass

        @staticmethod
        def warning(*a, **k):
            pass

        @staticmethod
        def error(*a, **k):
            pass

        @staticmethod
        def debug(*a, **k):
            pass

    event.filter = filter
    event.AstrMessageEvent = AstrMessageEvent
    star.Context = Context
    star.Star = Star
    star.register = register
    msg.Image = Image
    msg.Plain = Plain
    api.logger = logger
    api.AstrBotConfig = AstrBotConfig
    astrbot.api = api

    class UnifiedMessageOrigin:
        def __init__(self, session_id="", group_id="", platform="", **kw):
            self.session_id = session_id
            self.group_id = group_id
            self.platform = platform
            for k, v in kw.items():
                setattr(self, k, v)

        def to_dict(self):
            return {"session_id": self.session_id, "group_id": self.group_id,
                    "platform": self.platform}

    core_umo2.UnifiedMessageOrigin = UnifiedMessageOrigin
