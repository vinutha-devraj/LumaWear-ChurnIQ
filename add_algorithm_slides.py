from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt


SOURCE = Path(
    r"C:\Users\vinus\AppData\Local\Packages\5319275A.WhatsAppDesktop_cv1g1gvanyjgm\LocalState\sessions\9A1D27D7F74FE2722F94BA458E037C8FEBFBB995\transfers\2026-38\Phase1_PPT_final_15_exhib.pptx"
)
OUTPUT = Path(__file__).with_name("Phase1_PPT_final_15_exhib_with_algorithms_viva.pptx")

NAVY = RGBColor(31, 78, 121)
BLUE = RGBColor(47, 117, 181)
LIGHT_BLUE = RGBColor(221, 235, 247)
PALE_BLUE = RGBColor(242, 247, 252)
INK = RGBColor(31, 41, 55)
MUTED = RGBColor(89, 99, 112)
WHITE = RGBColor(255, 255, 255)
GREEN = RGBColor(70, 130, 80)


def add_text(slide, text, left, top, width, height, size=16, bold=False,
             color=INK, align=PP_ALIGN.LEFT, font="Calibri"):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = Inches(0.08)
    frame.margin_right = Inches(0.08)
    frame.margin_top = Inches(0.04)
    frame.margin_bottom = Inches(0.04)
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def add_header(slide, title, subtitle=None):
    bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.22), Inches(0.28), Inches(9.48), Inches(0.58)
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()
    add_text(slide, title, 0.34, 0.35, 9.2, 0.4, size=24, bold=True, color=WHITE)
    if subtitle:
        add_text(slide, subtitle, 0.35, 0.94, 9.1, 0.3, size=11, color=MUTED)


def add_card(slide, left, top, width, height, heading, body, accent=BLUE,
             body_size=13):
    card = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    card.fill.solid()
    card.fill.fore_color.rgb = PALE_BLUE
    card.line.color.rgb = LIGHT_BLUE
    card.line.width = Pt(1)
    stripe = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(0.11), Inches(height)
    )
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = accent
    stripe.line.fill.background()
    add_text(slide, heading, left + 0.22, top + 0.14, width - 0.34, 0.35,
             size=16, bold=True, color=NAVY)
    add_text(slide, body, left + 0.22, top + 0.55, width - 0.34, height - 0.66,
             size=body_size, color=INK)


def add_algorithm_slide(prs, number, title, subtitle, analogy, what, how, result):
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    for shape in list(slide.shapes):
        sp = shape._element
        sp.getparent().remove(sp)
    add_header(slide, f"ALGORITHM {number} | {title}", subtitle)
    add_card(slide, 0.45, 1.35, 2.1, 4.85, "ROLE", analogy, accent=GREEN, body_size=14)
    add_card(slide, 2.8, 1.35, 3.1, 2.15, "WHAT IT IS", what, body_size=13)
    add_card(slide, 6.15, 1.35, 3.1, 2.15, "HOW IT WORKS", how, accent=BLUE, body_size=12)
    add_card(slide, 2.8, 3.75, 6.45, 2.45, "PROJECT OUTPUT", result, accent=GREEN, body_size=13)
    return slide


def add_pseudocode_slide(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    for shape in list(slide.shapes):
        sp = shape._element
        sp.getparent().remove(sp)
    add_header(slide, "PSEUDOCODE | END-TO-END CHURN ANALYSIS", "Simplified logic used by the LumaWear ChurnIQ pipeline")
    pseudocode = (
        "INPUT: customer activity and transaction data\n"
        "\n"
        "1. schema <- infer_schema(data)\n"
        "2. remove ID and date columns\n"
        "3. numeric data <- median_impute + standardize\n"
        "4. category data <- frequent_impute + one_hot_encode\n"
        "5. model <- train_XGBoost(processed_data, labels)\n"
        "6. probability <- model.predict_proba(customer)\n"
        "7. drivers <- SHAP(model, customer)\n"
        "8. risk <- classify(probability)\n"
        "9. action <- recommend(drivers, customer_behavior)\n"
        "\n"
        "OUTPUT: probability, risk level, explanation, recommendation"
    )
    panel = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.65), Inches(1.35), Inches(8.7), Inches(4.95)
    )
    panel.fill.solid()
    panel.fill.fore_color.rgb = RGBColor(247, 249, 252)
    panel.line.color.rgb = LIGHT_BLUE
    box = add_text(slide, pseudocode, 0.95, 1.62, 8.1, 4.4, size=16, color=INK, font="Consolas")
    box.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    add_text(slide, "The same sequence is used for one customer or for batch analysis.", 0.85, 6.38, 8.4, 0.3, size=12, color=MUTED, align=PP_ALIGN.CENTER)


def add_novelty_slide(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    for shape in list(slide.shapes):
        sp = shape._element
        sp.getparent().remove(sp)
    add_header(slide, "WHAT IS NEW IN OUR PROJECT?", "The algorithms are established; our contribution is the integrated, usable solution.")
    add_card(slide, 0.55, 1.35, 4.15, 1.25, "1. LIVE E-COMMERCE SIGNALS", "We extract 21 current behavioral features directly from LumaWear customer activity and MongoDB instead of relying only on an old static dataset.", accent=BLUE, body_size=12)
    add_card(slide, 5.0, 1.35, 4.15, 1.25, "2. DOMAIN-SPECIFIC FEATURES", "The model uses e-commerce signals such as cart actions, product views, order frequency, spend, and days since last activity.", accent=GREEN, body_size=12)
    add_card(slide, 0.55, 2.95, 4.15, 1.25, "3. PREDICTION TO ACTION", "Many systems stop at a churn score. Our system combines probability, SHAP reasons, risk tier, and a retention recommendation in one response.", accent=BLUE, body_size=12)
    add_card(slide, 5.0, 2.95, 4.15, 1.25, "4. REAL-TIME ADMIN WORKFLOW", "The admin can search a customer, analyze risk, view raw signals, analyze batches, and trigger a controlled retention campaign.", accent=GREEN, body_size=12)
    add_card(slide, 0.55, 4.55, 8.6, 1.25, "OUR HONEST CONTRIBUTION", "We are not claiming to invent XGBoost or SHAP. Our contribution is adapting proven algorithms into an explainable, live, e-commerce churn and retention system that connects data, prediction, explanation, and action.", accent=NAVY, body_size=13)


def main():
    prs = Presentation(str(SOURCE))
    original_slide_count = len(prs.slides)
    add_header_slide = prs.slides.add_slide(prs.slide_layouts[1])
    for shape in list(add_header_slide.shapes):
        sp = shape._element
        sp.getparent().remove(sp)
    add_header(add_header_slide, "ALGORITHMS USED", "LumaWear ChurnIQ: prediction, explanation, and retention decision flow")
    add_card(add_header_slide, 0.55, 1.45, 2.0, 3.9, "1. PREPARE", "Infer the schema and clean 21 live customer features.\n\n20 numeric features + 1 categorical feature.", accent=BLUE)
    add_card(add_header_slide, 2.75, 1.45, 2.0, 3.9, "2. PREDICT", "XGBoost learns non-linear relationships and returns a continuous churn probability.", accent=GREEN)
    add_card(add_header_slide, 4.95, 1.45, 2.0, 3.9, "3. EXPLAIN", "SHAP ranks the customer-specific factors that increase or reduce the score.", accent=BLUE)
    add_card(add_header_slide, 7.15, 1.45, 2.0, 3.9, "4. ACT", "Risk tiering and feature-aware recommendations support proactive retention.", accent=GREEN)

    add_algorithm_slide(
        prs, 1, "Schema Inference and Preprocessing", "Feature preparation before model training and inference",
        "The data organizer: turns changing customer data into a consistent model input.",
        "An automated schema and preprocessing pipeline. It detects the target, IDs, dates, numeric columns, and categories without hardcoding the input file.",
        "1. Detect churn target and drop user_id/as_of_date.\n2. Fill numeric gaps with the median.\n3. Fill categorical gaps with the most frequent value.\n4. Standardize numeric values and one-hot encode the order category.",
        "The model receives a stable feature matrix: 21 raw features become 29 post-encoding features. Unknown categories are ignored safely."
    )
    add_algorithm_slide(
        prs, 2, "XGBoost Classifier", "Main supervised learning algorithm for churn probability",
        "A committee of sequential decision trees that learns from earlier mistakes.",
        "XGBoost is a gradient-boosted tree ensemble. Each new tree focuses on errors made by the existing ensemble, allowing it to learn non-linear customer behavior patterns.",
        "300 trees, max depth 6, learning rate 0.05, row and feature subsampling of 0.8, log-loss objective, and class weighting for churn imbalance.",
        "The trained model returns P(churn) from 0 to 1. On the LumaWear artifact, 5-fold stratified CV ROC-AUC is 0.837 +/- 0.0108."
    )
    add_algorithm_slide(
        prs, 3, "SHAP Explainability", "Customer-level and global feature importance",
        "A transparent audit trail: shows which features pushed each prediction up or down.",
        "SHAP TreeExplainer assigns each feature a contribution value relative to the model baseline. The absolute contribution measures influence; the sign shows direction.",
        "For each customer, transform the input through the same preprocessing pipeline, calculate SHAP values, sort by absolute value, and return the top five drivers.",
        "The dashboard can say why a customer is at risk, for example: more days since last login increases churn, while recent activity reduces it. Global importance is led by activity_event_count_30d."
    )
    add_algorithm_slide(
        prs, 4, "Risk Classification and Timeline", "Converting a probability into an actionable risk tier",
        "A calibrated decision layer that makes a continuous score easy to interpret.",
        "The model probability remains continuous for ranking customers. A deterministic threshold map converts it into four business-facing risk categories.",
        "0.00-0.2499 = Low; 0.25-0.4999 = Medium; 0.50-0.7499 = High; 0.75-1.00 = Very High. The same tier produces a 90-day timeline message.",
        "The response includes churn_probability, churn_percentage, churn_label, risk_level, and churn_timeline. A binary churn decision uses the 0.50 threshold, while the probability preserves detail."
    )
    add_algorithm_slide(
        prs, 5, "Personalized Retention Recommendation", "Turning explanations into customer-specific action",
        "A decision-support layer that connects model output to a retention response.",
        "A rule-based recommendation engine that combines SHAP drivers, current feature values, and churn probability. It does not retrain the model or invent unsupported actions.",
        "Read the strongest drivers, inspect behavioral signals such as cart actions, orders, tenure, and recent activity, then rank up to three relevant retention actions by priority.",
        "Examples include a cart-abandonment reminder when cart activity is high but orders are zero, or an onboarding journey for a recently created account."
    )
    add_pseudocode_slide(prs)
    add_novelty_slide(prs)

    # Keep the reference slides at the end of the presentation.
    slide_ids = prs.slides._sldIdLst
    algorithm_ids = list(slide_ids[original_slide_count:])
    for slide_id in algorithm_ids:
        slide_ids.remove(slide_id)
    insert_at = min(12, len(slide_ids))
    for offset, slide_id in enumerate(algorithm_ids):
        slide_ids.insert(insert_at + offset, slide_id)

    prs.save(str(OUTPUT))
    print(f"Created {OUTPUT}")
    print(f"Total slides: {len(prs.slides)}")


if __name__ == "__main__":
    main()