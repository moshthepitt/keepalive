"""Pure state machine for KeepAlive sleep and screen-dimming toggles."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class KeepAliveState:
    sleep: bool = True
    screen: bool = True
    last_sleep: bool = True
    last_screen: bool = True

    def __post_init__(self) -> None:
        if self.sleep or self.screen:
            self.last_sleep = self.sleep
            self.last_screen = self.screen
        elif not self.last_sleep and not self.last_screen:
            self.last_sleep = True
            self.last_screen = True

    @property
    def active(self) -> bool:
        return self.sleep or self.screen

    @property
    def mode(self) -> str:
        if self.sleep and self.screen:
            return "full"
        if self.sleep:
            return "sleep"
        if self.screen:
            return "screen"
        return "off"

    @property
    def icon_name(self) -> str:
        return f"keepalive-{self.mode}"

    @property
    def short_label(self) -> str:
        if self.sleep and self.screen:
            return "Active (Sleep + Screen)"
        if self.sleep:
            return "Active (Sleep Only)"
        if self.screen:
            return "Active (Screen Only)"
        return "Off (Normal Sleep)"

    @property
    def tooltip_title(self) -> str:
        return f"KeepAlive — {self.short_label}"

    @property
    def tooltip_description(self) -> str:
        lines = [
            f"Prevent Sleep: {'ON' if self.sleep else 'OFF'}",
            f"Prevent Screen Dimming & Lock: {'ON' if self.screen else 'OFF'}",
            "Left-click: Toggle  •  Middle-click: Cycle  •  Right-click: Options",
        ]
        return "\n".join(lines)

    @property
    def notification_body(self) -> str:
        if self.sleep and self.screen:
            return "Blocking system sleep and screen dimming/locking"
        if self.sleep:
            return "Blocking system sleep (screen can still dim/lock)"
        if self.screen:
            return "Blocking screen dimming/locking (system sleep allowed)"
        return "Normal sleep and screen dimming restored"

    def set_flags(self, *, sleep: bool | None = None, screen: bool | None = None) -> bool:
        old = (self.sleep, self.screen)
        if sleep is not None:
            self.sleep = bool(sleep)
        if screen is not None:
            self.screen = bool(screen)
        if self.sleep or self.screen:
            self.last_sleep = self.sleep
            self.last_screen = self.screen
        return (self.sleep, self.screen) != old

    def toggle_master(self) -> bool:
        """Left-click / `keepalive toggle`: turns off if active, restores last mode if off."""
        if self.active:
            return self.set_flags(sleep=False, screen=False)
        target_sleep = self.last_sleep
        target_screen = self.last_screen
        if not target_sleep and not target_screen:
            target_sleep, target_screen = True, True
        return self.set_flags(sleep=target_sleep, screen=target_screen)

    def toggle_sleep(self) -> bool:
        return self.set_flags(sleep=not self.sleep)

    def toggle_screen(self) -> bool:
        return self.set_flags(screen=not self.screen)

    def cycle_mode(self) -> bool:
        """Middle-click: Full -> Sleep Only -> Off -> Full."""
        if self.sleep and self.screen:
            return self.set_flags(sleep=True, screen=False)
        if self.sleep and not self.screen:
            return self.set_flags(sleep=False, screen=False)
        return self.set_flags(sleep=True, screen=True)

    def to_dict(self) -> dict[str, object]:
        return {
            "active": self.active,
            "mode": self.mode,
            "sleep": self.sleep,
            "screen": self.screen,
            "label": self.short_label,
        }
