"""What the owner sends to the bot gets no sign on it: "typing" says that Raven works on it."""

from tests.raven.made_up_files import photo
from tests.raven.world import World


def test_the_bot_puts_no_reaction_on_anything(world: World) -> None:
    world.types("who waits?")
    world.draft("yo")
    world.replies("shorter")
    world.gives_file(photo("LINE"))
    world.push_to_bot(sticker={"emoji": "x"}, forward_origin={"type": "hidden_user"})
    world.settle()
    assert "isn't in a pack" in world.told[-1]  # The bot takes the pack from it, and no words of anyone.
    assert "setMessageReaction" not in {method for method, _ in world.telegram.calls}
