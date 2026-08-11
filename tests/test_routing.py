import unittest

from app.routing import Intent, route_question


class RoutingTests(unittest.TestCase):
    def test_default_route_is_knowledge_qa(self) -> None:
        self.assertEqual(route_question("七天无理由规则是什么？").intent, Intent.KNOWLEDGE_QA)

    def test_generic_shipping_policy_is_knowledge_qa(self) -> None:
        self.assertEqual(route_question("普通商品多久发货？").intent, Intent.KNOWLEDGE_QA)

    def test_refund_policy_is_knowledge_qa(self) -> None:
        self.assertEqual(route_question("退款政策是什么？").intent, Intent.KNOWLEDGE_QA)

    def test_product_price_routes_to_product_query(self) -> None:
        self.assertEqual(route_question("这个商品多少钱？").intent, Intent.PRODUCT_QUERY)

    def test_product_stock_routes_to_product_query(self) -> None:
        self.assertEqual(route_question("P1001 库存多少？").intent, Intent.PRODUCT_QUERY)

    def test_order_number_routes_to_order_query(self) -> None:
        self.assertEqual(route_question("查询 ORD-10001").intent, Intent.ORDER_QUERY)

    def test_logistics_routes_to_order_query(self) -> None:
        self.assertEqual(route_question("它的物流到哪里了？").intent, Intent.ORDER_QUERY)

    def test_document_list_routes_to_document_management(self) -> None:
        self.assertEqual(route_question("知识库里有哪些文档？").intent, Intent.DOCUMENT_MANAGEMENT)

    def test_upload_routes_to_document_management(self) -> None:
        self.assertEqual(route_question("怎么上传资料？").intent, Intent.DOCUMENT_MANAGEMENT)

    def test_refund_has_priority_over_order_query(self) -> None:
        self.assertEqual(route_question("给订单 ORD-10001 退款").intent, Intent.HUMAN_CONFIRMATION)

    def test_change_address_requires_human_confirmation(self) -> None:
        self.assertEqual(route_question("修改订单收货地址").intent, Intent.HUMAN_CONFIRMATION)

    def test_route_contains_explainable_reason(self) -> None:
        decision = route_question("商品价格")
        self.assertGreater(decision.confidence, 0.9)
        self.assertIn("商品", decision.reason)


if __name__ == "__main__":
    unittest.main()
