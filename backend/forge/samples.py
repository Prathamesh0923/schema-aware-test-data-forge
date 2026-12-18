"""Built-in sample schema (mirrors examples/shop.sql) so the UI works without a database."""
from __future__ import annotations

from .model import (CheckConstraint as Ck, Column as C, ForeignKey as FK, Schema, Table as T,
                    UniqueConstraint as U)


def shop_schema() -> Schema:
    s = Schema(name="public", enums={"order_status": ["pending", "paid", "shipped", "cancelled"]})
    ser = "nextval('seq'::regclass)"
    s.tables = {
        "departments": T("departments", [C("id", "integer", False, ser), C("name", "character varying(60)", False),
                                         C("head_id", "integer", True)],
                         ["id"], [U("departments_name_key", ["name"])],
                         [FK("departments_head_id_fkey", ["head_id"], "employees", ["id"])]),
        "employees": T("employees", [C("id", "integer", False, ser), C("department_id", "integer", False),
                                     C("manager_id", "integer", True),
                                     C("full_name", "character varying(80)", False),
                                     C("email", "character varying(120)", False),
                                     C("salary", "numeric(10,2)", False)],
                       ["id"], [U("employees_email_key", ["email"])],
                       [FK("employees_department_id_fkey", ["department_id"], "departments", ["id"]),
                        FK("employees_manager_id_fkey", ["manager_id"], "employees", ["id"])],
                       [Ck("employees_salary_check", "CHECK (((salary >= (30000)::numeric) AND (salary <= (250000)::numeric)))")]),
        "customers": T("customers", [C("id", "integer", False, ser), C("first_name", "character varying(40)", False),
                                     C("last_name", "character varying(40)", False),
                                     C("email", "character varying(120)", False),
                                     C("phone", "character varying(30)", True), C("age", "integer", True),
                                     C("created_at", "timestamp with time zone", False, "now()")],
                       ["id"], [U("customers_email_key", ["email"])], [],
                       [Ck("customers_age_check", "CHECK (((age >= 18) AND (age <= 99)))")]),
        "customer_profiles": T("customer_profiles", [C("customer_id", "integer", False), C("bio", "text", True),
                                                     C("website", "character varying(100)", True)],
                               ["customer_id"], [],
                               [FK("customer_profiles_customer_id_fkey", ["customer_id"], "customers", ["id"])]),
        "products": T("products", [C("id", "integer", False, ser), C("sku", "character(8)", False),
                                   C("name", "character varying(80)", False), C("price", "numeric(8,2)", False)],
                      ["id"], [U("products_sku_key", ["sku"])], [],
                      [Ck("products_price_check", "CHECK ((price > (0)::numeric))")]),
        "orders": T("orders", [C("id", "integer", False, ser), C("customer_id", "integer", False),
                               C("status", "order_status", False, "'pending'::order_status"),
                               C("placed_at", "date", False), C("shipped_at", "date", True)],
                    ["id"], [], [FK("orders_customer_id_fkey", ["customer_id"], "customers", ["id"])],
                    [Ck("orders_check", "CHECK (((shipped_at IS NULL) OR (shipped_at >= placed_at)))")]),
        "order_items": T("order_items", [C("order_id", "integer", False), C("product_id", "integer", False),
                                         C("quantity", "integer", False)],
                         ["order_id", "product_id"], [],
                         [FK("order_items_order_id_fkey", ["order_id"], "orders", ["id"]),
                          FK("order_items_product_id_fkey", ["product_id"], "products", ["id"])],
                         [Ck("order_items_quantity_check", "CHECK (((quantity > 0) AND (quantity <= 20)))")]),
    }
    return s
