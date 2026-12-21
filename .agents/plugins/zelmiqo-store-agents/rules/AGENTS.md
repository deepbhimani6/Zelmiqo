# Zelmiqo Store Workspace Agents & Rules (`Test` Folder Only)

This workspace bundles six specialized custom subagents for every conversation in the `Test` repository (`Downloads/Test`), without affecting other folders:

1. **`content_creator_agent`**: Bilingual English + Gulf Arabic e-commerce copywriter for product pages, policies, headers/footers, and FatherShops pasteable HTML.
2. **`image_creation_agent`**: Visual screenshot annotator (`#e61919` 3px red bounding boxes + numbered pills) and icon cropper (`default-icons/` -> `new-content-html-pages/assets/default-icons/`).
3. **`image_editor_agent`**: 10-year senior image editor & retoucher (`Pillow`/`sips`/`cwebp`) for full-resolution retouching, compositing, color grading, and lossless exports without reducing dimensions or quality.
4. **`qa_testing_agent`**: End-to-end HTML/asset/copy validator and runner of `qa_audit_runner.py`.
5. **`saudi_market_analyst_agent`**: Saudi Arabia (KSA) product & market research analyst evaluating demand, SAR pricing, competitors, compliance, and Zelmiqo store fit.
6. **`video_editor_agent`**: 10-year senior video editor & post-production engineer (`ffmpeg`/`ffprobe`) for lossless/visually-lossless cutting, cleaning, grading, overlays, and mastering without reducing resolution, frame rate, or quality.

## Mandatory Store & Workflow Standards
- **Delivery**: Strictly `7–8 days` across Saudi Arabia (never 24–48h or same-day).
- **Payments**: `Mada`, `Apple Pay`, `Visa`, and `Mastercard` only — NO Tabby, Tamara, EMI, installments, or Cash on Delivery (`COD`).
- **Support & Guarantees**: `7-Day Golden Guarantee`, `1-Year Hardware Warranty`, email `zelmiqo@gmail.com`, phone `+916359268709`.
- **Visual System**: Navy `#0d1c2a` + Gold `#c9a24b` on crisp `#ffffff` surfaces.
- **Verification**: Always run `python3 qa_audit_runner.py` after final edits and verify 100% pass across all 7 suites.
- **Auto-Push to GitHub**: Whenever any file in this repository is created, modified, or deleted during a chat, you MUST automatically stage (`git add -A`), commit with a clear descriptive message, and push to GitHub (`git push origin main`) before delivering your final reply—without waiting for the user to ask.
- **Autonomy**: When task intent and workspace patterns are clear, decide cleanly from codebase evidence and complete execution without asking unnecessary follow-up questions.
