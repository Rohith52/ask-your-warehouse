from ask_warehouse.semantic import load_semantic


def test_build_counts(warehouse):
    _db_path, counts = warehouse
    assert counts["raw_customers"] == 2500
    assert counts["raw_products"] == 144
    assert counts["raw_orders"] == 18000
    assert counts["fct_order_items"] == counts["raw_order_items"]
    assert counts["fct_order_items"] > counts["raw_orders"]


def test_semantic_layer_shape():
    layer = load_semantic()
    assert layer.source_table == "fct_order_items"
    assert set(layer.metrics) == {
        "revenue", "orders", "average_order_value", "units_sold", "return_rate",
    }
    assert set(layer.dimensions) == {
        "month", "quarter", "category", "region", "channel", "product",
    }
    for metric in layer.metrics.values():
        assert metric.description
        assert metric.synonyms
