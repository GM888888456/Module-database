import pytest
from pydantic import ValidationError

from amo_data.schemas import ContextRetrieveRequest


def test_context_retrieval_accepts_product_scope():
    request = ContextRetrieveRequest(
        query="会员价格",
        domains=["public_product_knowledge"],
        product_key="reader_dushoubu",
    )
    assert request.product_key == "reader_dushoubu"


def test_context_retrieval_rejects_empty_product_key():
    with pytest.raises(ValidationError):
        ContextRetrieveRequest(query="会员价格", product_key="")
