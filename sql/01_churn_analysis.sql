-- Customer Churn & Revenue Retention Analytics
-- Table: customers (cleaned Telco churn data loaded into SQLite/PostgreSQL)
-- Churn is 'Yes' / 'No'. Revenue at risk = MonthlyCharges of churned customers.

-- 1. Overall KPIs: customers, churned, churn %, monthly revenue, revenue at risk
SELECT
    COUNT(*) AS total_customers,
    SUM(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END) AS churned_customers,
    ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct,
    ROUND(SUM(MonthlyCharges), 2) AS monthly_revenue,
    ROUND(SUM(CASE WHEN Churn = 'Yes' THEN MonthlyCharges ELSE 0 END), 2) AS revenue_at_risk
FROM customers;

-- 2. Churn by contract type (expect month-to-month to be worst)
SELECT Contract,
       COUNT(*) AS customers,
       ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct,
       ROUND(SUM(CASE WHEN Churn = 'Yes' THEN MonthlyCharges ELSE 0 END), 2) AS revenue_at_risk
FROM customers
GROUP BY Contract
ORDER BY churn_rate_pct DESC;

-- 3. Churn by tenure band
SELECT CASE
           WHEN tenure <= 6 THEN '0-6 months'
           WHEN tenure <= 12 THEN '7-12 months'
           WHEN tenure <= 24 THEN '13-24 months'
           WHEN tenure <= 48 THEN '25-48 months'
           ELSE '49+ months'
       END AS tenure_band,
       COUNT(*) AS customers,
       ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct
FROM customers
GROUP BY tenure_band
ORDER BY churn_rate_pct DESC;

-- 4. Churn by internet service and support add-ons
SELECT InternetService, TechSupport, OnlineSecurity,
       COUNT(*) AS customers,
       ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct
FROM customers
GROUP BY InternetService, TechSupport, OnlineSecurity
ORDER BY churn_rate_pct DESC;

-- 5. Churn by payment method
SELECT PaymentMethod,
       COUNT(*) AS customers,
       ROUND(100.0 * AVG(CASE WHEN Churn = 'Yes' THEN 1 ELSE 0 END), 2) AS churn_rate_pct
FROM customers
GROUP BY PaymentMethod
ORDER BY churn_rate_pct DESC;

-- 6. Average monthly charges: churned vs retained
SELECT Churn,
       COUNT(*) AS customers,
       ROUND(AVG(MonthlyCharges), 2) AS avg_monthly_charges,
       ROUND(AVG(tenure), 1) AS avg_tenure_months
FROM customers
GROUP BY Churn;
