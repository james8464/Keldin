# AQA Economics diagram labels

A visual review of Figure 4 on page 5 of the Paper 3 preview, seed 26080104, showed a supply line crossing both equilibrium labels. The same placement was used in the written mark schemes. Separate checks found the vertical axis touching long captions and curves crossing the production frontier and Lorenz labels.

The renderer now places the equilibrium labels outside the two actual intersections. It uses the same segment intersection calculation as the externality graph. Both frontier names follow the endpoints. The Lorenz key shows each curve’s original line style. Axis labels share one placement rule. No economic inputs, curve points, answer keys or scoring rules changed.

The tests in tests/test_aqa_economics_render_boundaries.py compare every text box with the segments of the rendered chart, including vertical lines. They check the emitted text order separately. All ten multiple-choice figures and fourteen written profiles failed at least one check before the change and passed afterwards. A bounding box touching a line can fail this test even when the printed glyphs are clear.
