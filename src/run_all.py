"""Run the whole pipeline: attach rates -> churn model -> Excel ROI workbook."""
import attach_analysis
import build_roi_workbook
import churn_model
from common import build_app_data

if __name__ == "__main__":
    attach_analysis.main()
    churn_model.main()
    build_roi_workbook.build()
    build_app_data()
    print("Done. Open outputs/Attach_Rate_ROI_Model.xlsx in Excel (it recalculates on open).")
