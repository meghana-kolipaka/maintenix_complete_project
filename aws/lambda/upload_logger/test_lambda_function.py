import unittest
from unittest import mock

import lambda_function as lf


def s3_event(key="problem_photos/leak%20photo.jpg", size=2048, name="ObjectCreated:Put"):
    return {"Records": [{"eventName": name,
                         "s3": {"bucket": {"name": "maintenix-photos"},
                                "object": {"key": key, "size": size}}}]}


class UploadLoggerTests(unittest.TestCase):
    def test_build_item_decodes_key_and_kind(self):
        item = lf.build_item(s3_event()["Records"][0])
        self.assertEqual(item["entity"], "PHOTO#problem_photos/leak photo.jpg")
        self.assertEqual(item["photo_kind"], "problem_photos")
        self.assertEqual(item["size_bytes"], 2048)
        self.assertTrue(item["valid_image_type"])

    def test_flags_non_image_extension(self):
        item = lf.build_item(s3_event(key="repair_photos/run.exe")["Records"][0])
        self.assertFalse(item["valid_image_type"])

    def test_handler_writes_one_item_per_created_object(self):
        table = mock.Mock()
        with mock.patch.object(lf, "_table", return_value=table):
            result = lf.lambda_handler(s3_event(), None)
        self.assertEqual(result, {"logged": 1})
        table.put_item.assert_called_once()

    def test_handler_ignores_delete_events(self):
        table = mock.Mock()
        with mock.patch.object(lf, "_table", return_value=table):
            result = lf.lambda_handler(s3_event(name="ObjectRemoved:Delete"), None)
        self.assertEqual(result, {"logged": 0})
        table.put_item.assert_not_called()


if __name__ == "__main__":
    unittest.main()
