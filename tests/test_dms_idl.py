"""MA_DataPayloadWrapper IDL bindings: CDR round trip and topic naming (A-GRA ICD 8.2.5)."""
import uuid

from dms import (
    ComparableRanking,
    DateTime,
    DestinationHandling,
    MA_DataPayloadWrapper,
    PayloadEncoding,
    system_id_topic,
)


def _sample(**over):
    kw = dict(
        payload_id=uuid.UUID("3b39bb83-d994-5f64-ae73-e62df8ec3c72").bytes,
        originator_id=uuid.uuid4().bytes,
        message_name="SystemStatus",
        priority=ComparableRanking(priority=1, precedence_within_priority=2),
        timestamp=DateTime(sec=1_700_000_000, nanosec=123_456_789),
        message_expiry=None,
        destination_routing=DestinationHandling.TOPIC_AND_SPECIFIC_DESTINATION,
        specific_destination_ids=[uuid.uuid4().bytes for _ in range(2)],
        encoding=PayloadEncoding.EXI,
        encoded_payload=list(b"\x80\x40\x00\xff"),
    )
    kw.update(over)
    return MA_DataPayloadWrapper(**kw)


def test_cdr_round_trip():
    s = _sample()
    back = MA_DataPayloadWrapper.deserialize(s.serialize())
    assert back == s
    assert bytes(back.encoded_payload) == b"\x80\x40\x00\xff"


def test_optional_expiry_round_trip():
    s = _sample(message_expiry=DateTime(sec=1_700_000_060, nanosec=0))
    assert MA_DataPayloadWrapper.deserialize(s.serialize()).message_expiry == s.message_expiry


def test_appendable_uses_xcdr2():
    # @appendable types are serialized with a DHEADER, so XCDR2 encapsulation is required.
    data = _sample().serialize()
    assert data[:2] in (b"\x00\x07", b"\x00\x09", b"\x00\x0a", b"\x00\x0b"), data[:4].hex()


def test_system_id_topic_name():
    # Example from ICD 8.2.5 item 2 (its "3b39Bb83ee" has a typo; the rule is what matters).
    assert system_id_topic("3b39bb83-d994-5f64-ae73-e62df8ec3c72") == "id_3B39BB83_D994_5F64_AE73_E62DF8EC3C72"
