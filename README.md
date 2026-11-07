# E-Commerce Data Quality Framework
Automated data quality testing, ETL reconciliation and predictive analytics on Olist.

## Pipeline
raw -> inject defects -> staging -> checks -> quarantine + target -> re-check -> EDA -> ML -> report

## Run
    python run_pipeline.py --seed 42
