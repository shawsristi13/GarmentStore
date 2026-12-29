import unittest

from services.catalog import (
    format_custom_attributes_for_input,
    format_variant_attributes,
    parse_variant_attributes,
)


class VariantAttributeTests(unittest.TestCase):
    def test_parse_multiline_attributes(self):
        self.assertEqual(
            parse_variant_attributes(
                "Storage: 128 GB\nMaterial: Stainless Steel"
            ),
            {
                "material": "Stainless Steel",
                "storage": "128 GB",
            },
        )

    def test_parse_mapping_and_normalize_keys(self):
        self.assertEqual(
            parse_variant_attributes(
                {"Model": "A15", "Warranty": "1 year"}
            ),
            {"model": "A15", "warranty": "1 year"},
        )

    def test_empty_attributes_are_allowed(self):
        self.assertEqual(parse_variant_attributes(""), {})
        self.assertEqual(parse_variant_attributes(None), {})

    def test_invalid_line_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_variant_attributes("Storage 128 GB")

    def test_duplicate_attribute_keys_are_rejected_case_insensitively(self):
        with self.assertRaises(ValueError):
            parse_variant_attributes("Model: A15\nmodel: A16")

    def test_custom_attribute_count_is_bounded(self):
        lines = "\n".join(f"key{i}: value{i}" for i in range(21))
        with self.assertRaises(ValueError):
            parse_variant_attributes(lines)

    def test_serialized_attribute_size_is_bounded(self):
        lines = "\n".join(f"key{i}: {'x' * 120}" for i in range(15))
        with self.assertRaises(ValueError):
            parse_variant_attributes(lines)

    def test_format_custom_variant_label(self):
        label = format_variant_attributes(
            {"storage": "128 GB", "model": "A15"},
            unit_of_measure="piece",
        )
        self.assertEqual(
            label,
            "Model: A15 · Storage: 128 GB (piece)",
        )

    def test_format_legacy_garment_attributes(self):
        label = format_variant_attributes(
            {"size": "M", "color": "Blue"},
            size="M",
            color="Blue",
            unit_of_measure="piece",
        )
        self.assertEqual(label, "Color: Blue · Size: M (piece)")

    def test_edit_form_hides_values_already_shown_in_legacy_fields(self):
        self.assertEqual(
            format_custom_attributes_for_input(
                {"size": "M", "color": "Blue", "storage": "128 GB"},
                size="M",
                color="Blue",
            ),
            "storage: 128 GB",
        )

    def test_edit_form_preserves_custom_size_attribute_without_legacy_value(self):
        self.assertEqual(
            format_custom_attributes_for_input(
                {"size": "128 GB", "model": "A15"}
            ),
            "model: A15\nsize: 128 GB",
        )


if __name__ == "__main__":
    unittest.main()
