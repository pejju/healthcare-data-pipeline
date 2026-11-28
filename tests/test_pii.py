"""Unit tests for PII discovery and protection (src/pii.py)."""
import pandas as pd
from pii import classify_column, mask_email, mask_phone, pseudonymise, redact_text


def test_email_column_is_detected_by_its_values_not_its_name():
    # the column is called "contact", but the values give it away
    result = classify_column("contact", pd.Series(["a@x.com", "b@y.org", "c@z.net"]))
    assert result["pii_type"] == "EMAIL" and result["detected_by"] == "values"


def test_phone_is_masked_keeping_last_four_digits():
    assert mask_phone(pd.Series(["+913218196001"]))[0] == "+91XXXXXX6001"


def test_email_is_masked_keeping_first_letter_and_domain():
    assert mask_email(pd.Series(["virajtiwari@example.net"]))[0] == "v****@example.net"


def test_pseudonymisation_is_consistent_but_depends_on_the_salt():
    ids = pd.Series(["P0001", "P0001", "P0002"])
    keys = pseudonymise(ids, salt="salt-A")
    assert keys[0] == keys[1]                                    # same patient -> same key (tables still join)
    assert keys[0] != keys[2]                                    # different patients -> different keys
    assert keys[0] != pseudonymise(ids, salt="salt-B")[0]        # different salt -> different key
    assert "P0001" not in keys[0]


def test_redaction_removes_names_phones_and_emails_from_free_text():
    note = "Follow-up call scheduled with Kritika Rau on +911779717751, results to k@x.com."
    result = redact_text(pd.Series([note]), {"NAME": ["Kritika Rau"]})[0]
    assert result == "Follow-up call scheduled with [NAME] on [PHONE], results to [EMAIL]."


def test_redaction_catches_malformed_email_from_the_register():
    # regression guard for the leak found in Step 6: an email with no '@' slipped past the pattern
    note = "Results will be emailed to chavviwallaexample.org."
    result = redact_text(pd.Series([note]), {"EMAIL": ["chavviwallaexample.org"]})[0]
    assert "chavviwalla" not in result
    assert "[EMAIL]" in result
