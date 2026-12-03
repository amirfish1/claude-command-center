"""Regression checks for the compact Queue panel header."""

import pathlib
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestQueueHeaderLayout(unittest.TestCase):
    def test_queue_search_shares_the_header_row_and_scope_is_prominent(self):
        """The back button has its own row and search shares the filter row."""
        index_html = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        app_css = (PROJECT_ROOT / "static" / "app.css").read_text(encoding="utf-8")

        queue_start = index_html.index('id="queuePanel"')
        header_start = index_html.index('class="files-header fq-field-row"', queue_start)
        header_end = index_html.index('<div class="files-queue-list"', header_start)
        header = index_html[header_start:header_end]

        back_row_start = index_html.index('<div class="fq-back-row">', queue_start)
        back_row_end = index_html.index('</div>', back_row_start)
        self.assertLess(back_row_end, header_start)
        self.assertIn('id="queueBackToList"', index_html[back_row_start:back_row_end])

        # The trigger replaced the native <select>.
        self.assertIn('id="queueScopeTrigger"', header)
        self.assertNotIn('id="queueScopeSelect"', header)
        # The search input is now in the ticket-filter row, which sits between
        # the field row and the ticket list (still inside the panel header area,
        # before the ticket list).
        self.assertIn('id="queueSearchInput"', header)
        self.assertNotIn('<div class="fq-search-row">', header)

        # Trigger pill CSS — the new design's values (mono 13px, weight 600,
        # #161b22 fill, #2b323b border, 6px radius).
        trigger_css = app_css[
            app_css.index('.fq-trigger {'):
            app_css.index('.fq-trigger:hover', app_css.index('.fq-trigger {'))
        ]
        self.assertIn('flex: 1 1 auto', trigger_css)
        self.assertIn('background: #161b22', trigger_css)
        self.assertIn('border: 1px solid #2b323b', trigger_css)
        self.assertIn('border-radius: 6px', trigger_css)

        # The field row does not wrap — the trigger truncates, not the controls.
        self.assertIn('.files-queue-panel .fq-field-row {', app_css)

    def test_secondary_queue_actions_live_in_the_more_menu(self):
        """Board, import, and wrapping should not crowd the Queue header.

        The queue-first board was removed entirely, so nothing populates the
        leftover #queueBoardMenuSlot placeholder any more. The remaining
        secondary actions (import doc, wrap toggle) live in the "more" menu
        and dismiss it via _closeQueueMoreMenu() after use.
        """
        index_html = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")

        queue_start = index_html.index('id="queuePanel"')
        header_end = index_html.index('<div class="files-queue-list"', queue_start)
        header = index_html[queue_start:header_end]

        more_start = header.index('id="queueMoreBtn"')
        more_menu = header[more_start:]
        self.assertIn('id="queueMoreMenu"', more_menu)
        self.assertIn('id="queueBoardMenuSlot"', more_menu)
        self.assertIn('id="queueImportDoc"', more_menu)
        self.assertIn('id="queueWrapToggle"', more_menu)

        # The old queue-first chrome (_qfEnsureChrome/_qfInit) is gone and
        # nothing fills the board slot from app.js any more.
        self.assertNotIn('function _qfEnsureChrome(', app_js)
        self.assertNotIn("getElementById('queueBoardMenuSlot')", app_js)

        # The more-menu open/close chrome still exists.
        more = app_js[
            app_js.index("const $queueMoreBtn = document.getElementById('queueMoreBtn');"):
            app_js.index('function openQueueTicketComposer(', app_js.index("const $queueMoreBtn = document.getElementById('queueMoreBtn');"))
        ]
        self.assertIn('function _closeQueueMoreMenu()', more)
        self.assertIn("$queueMoreMenu.classList.add('open');", more)

        # Both remaining secondary actions dismiss the more menu after use.
        import_block = app_js[
            app_js.index("const $queueImport = document.getElementById('queueImportDoc');"):
            app_js.index("// Status filter toggle (All | Open).", app_js.index("const $queueImport = document.getElementById('queueImportDoc');"))
        ]
        self.assertIn('_closeQueueMoreMenu();', import_block)
        wrap_block = app_js[
            app_js.index("const queueWrapToggle = document.getElementById('queueWrapToggle');"):
            app_js.index("const $queueSearch = document.getElementById('queueSearchInput');", app_js.index("const queueWrapToggle = document.getElementById('queueWrapToggle');"))
        ]
        self.assertIn('_closeQueueMoreMenu();', wrap_block)

    def test_scope_picker_retains_sub_queues_and_derived_family_scope(self):
        """Keep family metadata and every child available for queue scoping.

        The picker displays a flat latest-touch list; selecting a parent still
        includes its sub-queues through the derived family relationships.
        """
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")

        # Roots are derived from the live queue names, never hardcoded.
        derive = app_js[
            app_js.index('function _uxqRefreshFamilyRoots('):
            app_js.index('function _projectForRepoPath(')
        ]
        self.assertIn('_UXQ_FAMILY_ROOTS.clear()', derive)
        self.assertIn('count >= 2 || names.has(cand)', derive)
        self.assertIn('_uxqHealthCache', derive)

        # The available-scopes pass must NOT collapse children away — the
        # picker still needs them to build its groups.
        scopes = app_js[
            app_js.index('function _uxqAvailableScopes('):
            app_js.index('function _uxqRenderScopeSelect(')
        ]
        self.assertNotIn('_UXQ_FAMILY_ROOTS', scopes)

        # The new picker resolves parents via _uxqPickerParentOf (longest
        # root prefix), not the old <optgroup> nesting.
        self.assertIn('function _uxqPickerParentOf(', app_js)
        self.assertIn("n.startsWith(root + '-')", app_js)

        # Scope rendering still refreshes the shared trigger and work strip.
        render = app_js[
            app_js.index('function _uxqRenderScopeSelect('):
            app_js.index('function _uxqSetScopeLoading(')
        ]
        self.assertIn('_uxqRenderQueueTrigger', render)
        self.assertIn('_uxqRenderWorkingNow', render)

        # The row builder retains its optional tree treatment for callers.
        self.assertIn("r.child ? '<span class=\"fq-qp-tree\">└</span>'", app_js)

        # Families must be recomputed before anything asks whether a sub-queue
        # rolls up, otherwise the first paint renders a flat list.
        panel_start = app_js.index('function _renderQueuePanel(')
        panel = app_js[
            panel_start:
            app_js.index('_uxqResolvePanelProject(items, requestedProject)', panel_start)
        ]
        self.assertIn('_uxqRefreshFamilyRoots(items)', panel)

    def test_sub_queue_filter_lives_in_the_trigger_trailing_controls(self):
        """The main queue-picker hit target stays contiguous around the name."""
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")

        start = app_js.index('function _uxqRenderQueueTrigger(items, currentScope)')
        trigger = app_js[start:app_js.index('function _uxqRecentWorkItems(items', start)]

        # The sub-queue filter remains available, but it belongs with the
        # compact status controls at the trailing edge, not between the queue
        # name and repo where it steals the obvious dropdown click target.
        self.assertIn('+ drainGlyph + needsHtml + openHtml + subsHtml', trigger)
        self.assertIn("$trig.innerHTML = liveDot + nameHtml + ghHtml + repoHtml + right;", trigger)

    def test_mobile_trigger_wraps_trailing_controls_inside_its_width(self):
        """A family filter must not make the narrow status rail overflow."""
        app_css = (PROJECT_ROOT / "static" / "app.css").read_text(encoding="utf-8")

        mobile_right = app_css[
            app_css.index('#queuePanel.fq-mobile .fq-qp-trig-right {'):
            app_css.index('/* WORKING NOW mobile:', app_css.index('#queuePanel.fq-mobile .fq-qp-trig-right {'))
        ]

        # On the narrow rail this cluster moves to a bounded second line. It
        # may wrap internally for a needs-input count, but cannot extend past
        # the trigger's right edge.
        self.assertIn('flex: 1 1 100%', mobile_right)
        self.assertIn('min-width: 0', mobile_right)
        self.assertIn('flex-wrap: wrap', mobile_right)
        self.assertIn('justify-content: flex-end', mobile_right)

    def test_mobile_queue_header_keeps_scope_and_actions_on_one_row(self):
        """The compact scope trigger yields width before header actions wrap."""
        app_css = (PROJECT_ROOT / "static" / "app.css").read_text(encoding="utf-8")

        mobile_header = app_css[
            app_css.index('#queuePanel.fq-mobile .fq-field-row {'):
            app_css.index('#queuePanel.fq-mobile .fq-trigger {', app_css.index('#queuePanel.fq-mobile .fq-field-row {'))
        ]

        self.assertIn('flex-wrap: nowrap', mobile_header)

    def test_brief_resolved_rows_keep_a_relative_resolution_time(self):
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
        app_css = (PROJECT_ROOT / "static" / "app.css").read_text(encoding="utf-8")

        self.assertIn("fq-recent-resolved", app_js)
        self.assertIn("Last activity: ", app_js)
        self.assertIn("escapeHtml(_uxqRelTime(row.at))", app_js)
        self.assertNotIn("'resolved ' + _uxqRelTime(item.closed_at || row.at)", app_js)
        self.assertIn(".fq-recent-row.is-brief .fq-recent-resolved", app_css)

    def test_phone_queue_picker_sheet_survives_the_keyboard(self):
        """CCC-731: the phone picker sheet is pinned to the visible viewport.

        #queuePanel's height follows --app-vh, so with the keyboard up it
        collapses to ~100px; a sheet drawn inside it showed no queue rows.
        Touch screens also skip the filter autofocus that raised the keyboard.
        """
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
        app_css = (PROJECT_ROOT / "static" / "app.css").read_text(encoding="utf-8")

        sheet = app_css[
            app_css.index('#queuePanel.fq-mobile.fq-qp-viewport .fq-qp {'):
            app_css.index('}', app_css.index('#queuePanel.fq-mobile.fq-qp-viewport .fq-qp {'))
        ]
        self.assertIn('position: fixed', sheet)
        self.assertIn('var(--app-vh', sheet)
        self.assertIn('calc(100% - 360px)', app_css)

        open_fn = app_js[
            app_js.index('function _uxqPickerOpen('):
            app_js.index('function _uxqPickerClose()')
        ]
        self.assertIn("classList.toggle('fq-qp-viewport'", open_fn)
        self.assertIn("(pointer: coarse)", open_fn)
        self.assertLess(open_fn.index('if (touch || landing) return;'), open_fn.index('$f.focus()'))
