from django.test import SimpleTestCase

from chat.services.history import clean_messages, same_start
from chat.services.title import TitleSplitter
from chat.services.parsing import MAX_CHANGES, clean_memory_ops, clean_profile, clean_title, parse_llm_json


class ParseLlmJsonTests(SimpleTestCase):
    def test_plain_json(self):
        self.assertEqual(parse_llm_json('{"tone": "casual"}'), {"tone": "casual"})

    def test_markdown_fenced_json(self):
        raw = '```json\n{"tone": "casual"}\n```'
        self.assertEqual(parse_llm_json(raw), {"tone": "casual"})

    def test_json_surrounded_by_prose(self):
        raw = 'Sure! Here is the profile:\n{"tone": "formal"}\nHope that helps.'
        self.assertEqual(parse_llm_json(raw), {"tone": "formal"})

    def test_think_text_is_removed(self):
        raw = '<think>maybe {"tone": "wrong"}?</think>\n{"tone": "casual"}'
        self.assertEqual(parse_llm_json(raw), {"tone": "casual"})

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_llm_json("I could not infer anything.")


class CleanProfileTests(SimpleTestCase):
    def test_drops_invalid_and_placeholder_values(self):
        data = {
            "tone": "concise|detailed",  # template echoed back
            "language": "null",
            "topics": "not a list",
        }
        self.assertEqual(clean_profile(data), {})

    def test_keeps_valid_values_normalised(self):
        data = {"tone": "Casual", "topics": ["Docker", "docker", "", None], "memory": []}
        self.assertEqual(clean_profile(data), {"tone": "casual", "topics": ["docker"]})

    def test_non_dict_input(self):
        self.assertEqual(clean_profile(["not", "a", "dict"]), {})


class CleanMemoryOpsTests(SimpleTestCase):
    def test_valid_operations_pass_through(self):
        data = {"memory": [
            {"why": "x", "op": "add", "fact": "Allergic to peanuts", "importance": 10},
            {"why": "x", "op": "UPDATE", "id": "2", "fact": "Moved to Berlin", "importance": 7},
            {"why": "x", "op": "DELETE", "id": 3},
        ]}
        self.assertEqual(
            clean_memory_ops(data, n_existing=3),
            [
                {"op": "ADD", "fact": "Allergic to peanuts", "importance": 10},
                {"op": "UPDATE", "id": 2, "fact": "Moved to Berlin", "importance": 7},
                {"op": "DELETE", "id": 3},
            ],
        )

    def test_add_works_with_no_saved_memories(self):
        data = {"memory": [{"op": "ADD", "fact": "Uses Django", "importance": "8"},
                           {"op": "ADD", "fact": "Likes Rust", "importance": 99},
                           {"op": "ADD", "fact": ""}]}
        self.assertEqual(clean_memory_ops(data, n_existing=0), [
            {"op": "ADD", "fact": "Uses Django", "importance": 8},
            {"op": "ADD", "fact": "Likes Rust", "importance": 10},
        ])

    def test_noop_and_unknown_ops_are_dropped(self):
        data = {"memory": [{"op": "NOOP", "id": 1}, {"op": "MERGE", "id": 1}]}
        self.assertEqual(clean_memory_ops(data, n_existing=1), [])

    def test_invalid_ids_are_rejected(self):
        data = {"memory": [
            {"op": "DELETE", "id": 0},        # ids start at 1
            {"op": "DELETE", "id": 5},        # only 3 memories shown
            {"op": "DELETE", "id": True},     # bool is not an id
            {"op": "DELETE", "id": "abc"},
            {"op": "UPDATE", "id": 1},        # UPDATE without a fact
        ]}
        self.assertEqual(clean_memory_ops(data, n_existing=3), [])

    def test_same_memory_cannot_be_touched_twice(self):
        data = {"memory": [
            {"op": "UPDATE", "id": 1, "fact": "A", "importance": 5},
            {"op": "DELETE", "id": 1},
        ]}
        self.assertEqual(
            clean_memory_ops(data, n_existing=1),
            [{"op": "UPDATE", "id": 1, "fact": "A", "importance": 5}],
        )

    def test_changes_are_capped(self):
        # Even if the LLM tries to delete everything, at most MAX_CHANGES go through.
        data = {"memory": [{"op": "DELETE", "id": i} for i in range(1, 11)]}
        self.assertEqual(
            clean_memory_ops(data, n_existing=10),
            [{"op": "DELETE", "id": i} for i in range(1, MAX_CHANGES + 1)],
        )

    def test_garbage_input(self):
        self.assertEqual(clean_memory_ops("nope", n_existing=3), [])
        self.assertEqual(clean_memory_ops({"memory": "nope"}, n_existing=3), [])


class CleanTitleTests(SimpleTestCase):
    def test_tidies_title(self):
        self.assertEqual(clean_title(' "Speeding up\nDjango queries." '), "Speeding up Django queries")
        self.assertEqual(clean_title("**Peanut-free snacks**"), "Peanut-free snacks")

    def test_long_title_is_cut_at_a_word(self):
        title = clean_title("word " * 30)
        self.assertLessEqual(len(title), 60)
        self.assertTrue(title.endswith("word"))

    def test_empty_or_invalid(self):
        for value in (None, "", "   ", "null", 42, '""'):
            self.assertIsNone(clean_title(value))


class TitleSplitterTests(SimpleTestCase):
    def run_pieces(self, pieces):
        reply = TitleSplitter(pieces)
        return "".join(reply), reply.title

    def run_stream(self, reply, size=3):
        """Send the reply in small pieces, like a real stream."""
        return self.run_pieces(reply[i:i + size] for i in range(0, len(reply), size))

    def test_title_is_taken_off_the_reply(self):
        shown, title = self.run_stream("<title>Speeding up Django queries</title>\nUse select_related.")
        self.assertEqual(title, "Speeding up Django queries")
        self.assertEqual(shown, "Use select_related.")

    def test_line_break_after_title_arrives_separately(self):
        pieces = ["<title>Rain", "</title>", "\n", "\n", "Soft drops"]
        self.assertEqual(self.run_pieces(pieces), ("Soft drops", "Rain"))

    def test_empty_reply(self):
        self.assertEqual(self.run_pieces([]), ("", None))

    def test_leading_whitespace_is_allowed(self):
        shown, title = self.run_stream("\n <title>Snacks</title>Try roasted chana.")
        self.assertEqual((shown, title), ("Try roasted chana.", "Snacks"))

    def test_reply_without_title_is_unchanged(self):
        reply = "Sure! Here are some ideas."
        self.assertEqual(self.run_stream(reply), (reply, None))

    def test_reply_starting_with_other_tag_is_unchanged(self):
        reply = "<table>not a title</table>"
        self.assertEqual(self.run_stream(reply), (reply, None))

    def test_missing_closing_tag_drops_the_tag(self):
        shown, title = self.run_stream("<title>" + "x" * 300)
        self.assertIsNone(title)
        self.assertEqual(shown, "x" * 300)

    def test_short_reply_that_ends_early(self):
        self.assertEqual(self.run_stream("<ti"), ("<ti", None))
        self.assertEqual(self.run_stream("<title>Hi"), ("Hi", None))


class HistoryTests(SimpleTestCase):
    def msgs(self, *pairs):
        return [{"role": r, "content": c} for r, c in pairs]

    def test_new_message_adds_one(self):
        saved = self.msgs(("user", "Hi"), ("assistant", "Hello!"))
        shown = saved + self.msgs(("user", "Joke?"))
        self.assertEqual(same_start(saved, shown), 2)  # save 1 new message

    def test_regenerate_drops_old_reply(self):
        saved = self.msgs(("user", "Joke?"), ("assistant", "Old joke"))
        shown = self.msgs(("user", "Joke?"))
        self.assertEqual(same_start(saved, shown), 1)  # delete old reply, save nothing

    def test_edit_replaces_everything_after(self):
        saved = self.msgs(("user", "Hi"), ("assistant", "Hello!"), ("user", "Joke?"), ("assistant", "Ha"))
        shown = self.msgs(("user", "Hi"), ("assistant", "Hello!"), ("user", "Poem?"))
        self.assertEqual(same_start(saved, shown), 2)  # delete last 2, save "Poem?"

    def test_whitespace_does_not_count_as_a_change(self):
        self.assertEqual(same_start(self.msgs(("user", "Hi")), self.msgs(("user", "Hi \n"))), 1)

    def test_clean_messages(self):
        self.assertEqual(clean_messages([{"role": "user", "content": " Hi "}]),
                         [{"role": "user", "content": "Hi"}])
        self.assertIsNone(clean_messages([]))
        self.assertIsNone(clean_messages([{"role": "system", "content": "x"}]))  # unknown role
        self.assertIsNone(clean_messages([{"role": "user", "content": ""}]))     # empty text
        self.assertIsNone(clean_messages([{"role": "user", "content": "Hi"},
                                          {"role": "assistant", "content": "Yo"}]))  # must end with user
