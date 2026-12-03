from django.test import SimpleTestCase

from chat.services.history import clean_messages, same_start
from chat.services.parsing import clean_memory_ops, clean_profile, parse_llm_json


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
        data = {
            "tone": "Casual",
            "topics": ["Docker", "docker", "", None],
            "facts": [
                {"fact": "Uses Django", "why": "main skill", "importance": "8"},
                {"fact": "Likes Rust", "importance": 99},
                {"fact": "", "importance": 5},
                "not a dict",
            ],
        }
        self.assertEqual(
            clean_profile(data),
            {
                "tone": "casual",
                "topics": ["docker"],
                "facts": [
                    {"fact": "Uses Django", "importance": 8},
                    {"fact": "Likes Rust", "importance": 10},
                ],
            },
        )

    def test_non_dict_input(self):
        self.assertEqual(clean_profile(["not", "a", "dict"]), {})


class CleanMemoryOpsTests(SimpleTestCase):
    def test_valid_operations_pass_through(self):
        data = {"operations": [
            {"why": "x", "op": "add", "fact": "Allergic to peanuts", "importance": 10},
            {"why": "x", "op": "UPDATE", "id": "2", "fact": "Moved to Berlin", "importance": 7},
            {"why": "x", "op": "DELETE", "id": 3},
        ]}
        self.assertEqual(
            clean_memory_ops(data, n_existing=3, n_new=3),
            [
                {"op": "ADD", "fact": "Allergic to peanuts", "importance": 10},
                {"op": "UPDATE", "id": 2, "fact": "Moved to Berlin", "importance": 7},
                {"op": "DELETE", "id": 3},
            ],
        )

    def test_noop_and_unknown_ops_are_dropped(self):
        data = {"operations": [{"op": "NOOP", "id": 1}, {"op": "MERGE", "id": 1}]}
        self.assertEqual(clean_memory_ops(data, n_existing=1, n_new=2), [])

    def test_invalid_ids_are_rejected(self):
        data = {"operations": [
            {"op": "DELETE", "id": 0},        # ids start at 1
            {"op": "DELETE", "id": 5},        # only 3 memories shown
            {"op": "DELETE", "id": True},     # bool is not an id
            {"op": "DELETE", "id": "abc"},
            {"op": "UPDATE", "id": 1},        # UPDATE without a fact
        ]}
        self.assertEqual(clean_memory_ops(data, n_existing=3, n_new=5), [])

    def test_same_memory_cannot_be_touched_twice(self):
        data = {"operations": [
            {"op": "UPDATE", "id": 1, "fact": "A", "importance": 5},
            {"op": "DELETE", "id": 1},
        ]}
        self.assertEqual(
            clean_memory_ops(data, n_existing=1, n_new=2),
            [{"op": "UPDATE", "id": 1, "fact": "A", "importance": 5}],
        )

    def test_changes_are_capped_by_number_of_new_facts(self):
        # 1 new fact may change at most 1 existing memory, even if the LLM
        # tries to delete everything.
        data = {"operations": [{"op": "DELETE", "id": i} for i in range(1, 6)]}
        self.assertEqual(
            clean_memory_ops(data, n_existing=5, n_new=1), [{"op": "DELETE", "id": 1}]
        )

    def test_garbage_input(self):
        self.assertEqual(clean_memory_ops("nope", n_existing=3, n_new=1), [])
        self.assertEqual(clean_memory_ops({"operations": "nope"}, n_existing=3, n_new=1), [])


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
