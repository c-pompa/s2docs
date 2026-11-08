"""s2studio, Python half: registers the small-model tasks this plugin calls (live-action intent, Deadlock coach)."""


def register(ctx):
    ctx.register_auxiliary_task(
        "s2studio_intent", display_name="Source 2 Studio intents",
        description="Turns one sentence about a running CS2 game into s2docs' live-action JSON.")
    ctx.register_auxiliary_task(
        "s2studio_deadlock", display_name="Source 2 Studio: Deadlock coach",
        description="One- or two-sentence answers to a Deadlock player mid-match, from the dlcoach context.")
