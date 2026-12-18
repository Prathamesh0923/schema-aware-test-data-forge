-- Example schema (load into a local scratch database, then run `forge introspect`)
CREATE TYPE order_status AS ENUM ('pending', 'paid', 'shipped', 'cancelled');

CREATE TABLE departments (
  id         serial PRIMARY KEY,
  name       varchar(60) NOT NULL UNIQUE,
  head_id    integer                       -- nullable: circular FK to employees
);

CREATE TABLE employees (
  id            serial PRIMARY KEY,
  department_id integer NOT NULL REFERENCES departments(id),
  manager_id    integer REFERENCES employees(id),    -- self reference
  full_name     varchar(80) NOT NULL,
  email         varchar(120) NOT NULL UNIQUE,
  salary        numeric(10,2) NOT NULL CHECK (salary >= 30000 AND salary <= 250000)
);
ALTER TABLE departments ADD FOREIGN KEY (head_id) REFERENCES employees(id);

CREATE TABLE customers (
  id         serial PRIMARY KEY,
  first_name varchar(40) NOT NULL,
  last_name  varchar(40) NOT NULL,
  email      varchar(120) NOT NULL UNIQUE,
  phone      varchar(30),
  age        integer CHECK (age >= 18 AND age <= 99),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE customer_profiles (               -- one-to-one
  customer_id integer PRIMARY KEY REFERENCES customers(id),
  bio         text,
  website     varchar(100)
);

CREATE TABLE products (
  id    serial PRIMARY KEY,
  sku   char(8) NOT NULL UNIQUE,
  name  varchar(80) NOT NULL,
  price numeric(8,2) NOT NULL CHECK (price > 0)
);

CREATE TABLE orders (
  id          serial PRIMARY KEY,
  customer_id integer NOT NULL REFERENCES customers(id),
  status      order_status NOT NULL DEFAULT 'pending',
  placed_at   date NOT NULL,
  shipped_at  date,
  CHECK (shipped_at IS NULL OR shipped_at >= placed_at)
);

CREATE TABLE order_items (                     -- composite PK join table
  order_id   integer NOT NULL REFERENCES orders(id),
  product_id integer NOT NULL REFERENCES products(id),
  quantity   integer NOT NULL CHECK (quantity > 0 AND quantity <= 20),
  PRIMARY KEY (order_id, product_id)
);
