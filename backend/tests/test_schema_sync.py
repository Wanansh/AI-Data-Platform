import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.services.schema_sync import get_missing_raw_chat_columns


class RawChatSchemaSyncTests(unittest.TestCase):
    def test_legacy_raw_chat_schema_requires_media_columns(self):
        existing_columns = {
            'id',
            'local_id',
            'session_id',
            'sender_wxid',
            'sender_name',
            'content',
            'msg_type',
            'is_sender',
            'timestamp',
            'display_content',
            'extra_data',
            'source_db',
            'created_at',
            'status',
            'clean_content',
            'auto_category',
            'auto_flags',
            'reviewed_by',
            'reviewed_at',
        }

        missing = get_missing_raw_chat_columns(existing_columns)

        self.assertEqual(
            missing,
            [
                ('msg_server_id', 'BIGINT'),
                ('voice_path', 'VARCHAR(300)'),
            ],
        )


if __name__ == '__main__':
    unittest.main()
