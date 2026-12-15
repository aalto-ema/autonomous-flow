"""Results selection, analysis, repeat and export actions for the desktop."""

from typing import TYPE_CHECKING

from common.atomic_write import atomic_open
from typing import Any
from ui.qt import projects

from PySide6.QtWidgets import QFileDialog, QInputDialog


if TYPE_CHECKING:
    from ui.qt.window import MainWindow


class ResultsActions:
    def __init__(self, window: "MainWindow"):
        self.window = window

    def change_result_page(self, direction):
        w = self.window
        if "results" not in w.pending:
            w.result_offset = max(0, w.result_offset + direction * 50)
            self.refresh_results()

    def refresh_results(self):
        w = self.window
        query = w.search.text().strip()
        offset = w.result_offset
        filters = dict(w.filters)

        def ready(runs):
            if (
                query != w.search.text().strip()
                or offset != w.result_offset
                or filters != w.filters
            ):
                self.refresh_results()
                return
            self.show_results(runs)

        w.run(
            "results",
            lambda: projects.page(w.client.experiment, query, offset, filters),
            ready,
        )

    def show_results(self, runs):
        w = self.window
        w.next_page.setEnabled(len(runs) > 50)
        w.prev_page.setEnabled(w.result_offset > 0)
        previous = {
            self.result_for_index(i)[1].measurement_id
            for i in w.result_table.selectionModel().selectedRows()
        }
        if getattr(w, "history_measurement_id", None) is not None:
            previous = {w.history_measurement_id}
            w.history_measurement_id = None
        w.result_records = [(run, m) for run in runs[:50] for m in run.measurements]
        from ui.qt.history import result_label

        w.result_model.replace(
            [
                [
                    run.mixture_id,
                    m.measurement_id,
                    result_label(run, m, self.display_date(m.created_at)),
                    m.measurement_type,
                    m.status,
                    self.display_date(m.created_at),
                ]
                for run, m in w.result_records
            ]
        )

        if w.result_records:
            row = next(
                (
                    i
                    for i, (_, m) in enumerate(w.result_records)
                    if m.measurement_id in previous
                ),
                next(
                    (
                        i
                        for i, (_, m) in enumerate(w.result_records)
                        if m.status == "completed"
                    ),
                    0,
                ),
            )
            w.result_table.selectRow(
                w.results_filter.mapFromSource(w.result_model.index(row, 2)).row()
            )

    @staticmethod
    def display_date(value):
        from datetime import datetime

        try:
            return datetime.fromisoformat(value).astimezone().strftime("%d %b %Y %H:%M")
        except ValueError:
            return value

    def filter_results(self, *args):
        w = self.window
        w.result_offset = 0
        self.refresh_results()

    def result_for_index(self, index):
        w = self.window
        source = w.results_filter.mapToSource(index)
        if not source.isValid():
            raise ValueError("Select a saved measurement first.")
        return w.result_records[source.row()]

    def selected_result(self):
        w = self.window
        selection = w.result_table.selectionModel()
        current = selection.currentIndex()
        if selection.isSelected(current):
            return self.result_for_index(current)
        rows = selection.selectedRows()
        if not rows:
            raise ValueError("Select a saved measurement first.")
        return self.result_for_index(rows[0])

    def results_selection_changed(self, *args):
        w = self.window
        w.selection_timer.stop()
        w._last_measurement = None
        w.loaded_curves = []
        w.metric_rows = []
        w.metric_groups = {}
        w.result_metric_choice.clear()
        w.objective_model.replace([])
        w.loaded_note.clear()
        w.saved_axes.clear()
        w.saved_axes.set_axis_off()
        w.saved_canvas.draw_idle()
        if w.result_table.selectionModel().hasSelection():
            hint = "Select measurements with compatible axes to compare their curves."
            if w.result_plot_mode.currentIndex() == 1:
                hint = "Select a response and substance to compare."
            w.selection_timer.start()
        elif w.result_records:
            hint = "Select one or more measurements to plot."
        elif w.search.text().strip():
            hint = "No matching measurements. Clear or change the search."
        else:
            hint = "No saved experiment measurements in this workspace."
        w.result_plot_hint.setText(hint)

    def load_selected_results(self):
        w = self.window
        self.load_objectives()
        if w.result_plot_mode.currentIndex() == 0:
            self.load_result()
        else:
            self.metric_plot()

    def load_result(self, *args):
        w = self.window
        try:
            run, m = self.selected_result()
        except ValueError as error:
            w.message.setText(str(error))
            return
        records = [
            self.result_for_index(index)
            for index in w.result_table.selectionModel().selectedRows()
        ] or [(run, m)]
        if (
            len({item.measurement_type == "chronoamperometry" for _, item in records})
            > 1
        ):
            w.result_plot_hint.setText("Choose curves with the same x-axis units.")
            return
        selection = tuple(item.measurement_id for _, item in records)

        def loaded(values):
            if w.result_plot_mode.currentIndex() != 0:
                return
            current = tuple(
                self.result_for_index(i)[1].measurement_id
                for i in w.result_table.selectionModel().selectedRows()
            )
            if current != selection:
                if current:
                    self.load_result()
                return
            self.show_comparison(values)
            w.comparison_records = records

        w.run(
            "load-result",
            lambda: [
                w.client.experiment.load_saved_experiment_measurement(
                    run=r, measurement=item
                )
                for r, item in records
            ],
            loaded,
        )

    def show_loaded(self, measurement):
        w = self.window
        w.result_table.clearSelection()
        w.selection_timer.stop()
        self.show_comparison([measurement])

    def show_comparison(self, measurements):
        w = self.window
        w.comparison_records = []
        w.result_plot_mode.setCurrentIndex(0)
        w.mark_peaks.setEnabled(True)
        w._last_measurement = measurements[0]
        w.metric_rows = []
        w.loaded_curves = measurements
        w.result_plot_hint.setText(
            "Showing one measurement. Ctrl/Cmd-click another row to compare."
            if len(measurements) == 1
            else f"Comparing {len(measurements)} measurements."
        )
        series = [
            (f"Curve {i + 1} · {s.label}", s.x_values, s.currents_ua)
            for i, m in enumerate(measurements)
            for s in m.series
        ]
        w.draw_series(series, measurements[0].measurement_type, saved=True)
        w.saved_axes.set_axis_on()
        if w.mark_peaks.isChecked():
            for _, x, y in series:
                if len(y):
                    for i in {
                        max(range(len(y)), key=y.__getitem__),
                        min(range(len(y)), key=y.__getitem__),
                    }:
                        w.saved_axes.annotate(f"{y[i]:.3g} µA", (x[i], y[i]))
            w.saved_canvas.draw_idle()
        conditions = []
        for index in w.result_table.selectionModel().selectedRows():
            _, record = self.result_for_index(index)
            conditions.append(
                f"{record.measurement_name or record.measurement_type} · {self.display_date(record.created_at)}\n"
                + ", ".join(
                    f"{key.replace('_', ' ')}: {value}"
                    for key, value in record.settings.items()
                )
            )
        w.loaded_note.setText(
            "\n\n".join(conditions)
            + "\n\nSource files:\n"
            + "\n".join(
                f"Curve {i + 1}: {m.file_name}" for i, m in enumerate(measurements)
            )
        )

    def metric_plot(self):
        w = self.window
        records = [
            self.result_for_index(i)
            for i in w.result_table.selectionModel().selectedRows()
        ]
        if not records:
            w.message.setText("Select the measurement rows to compare.")
            return

        def fetch():
            rows = []
            for run, m in records:
                metrics = w.client.experiment.current_measurement_objectives(
                    measurement_id=m.measurement_id
                )
                concentrations = w.client.repository.mixture_substance_concentrations(
                    run.mixture_id
                )
                for c in concentrations:
                    for metric in metrics:
                        rows.append(
                            (
                                c.substance_label,
                                metric.metric_name,
                                metric.unit,
                                metric.analysis_version,
                                c.concentration_mol_l,
                                metric.value,
                                m.measurement_id,
                            )
                        )
            return rows

        def draw(rows):
            if w.result_plot_mode.currentIndex() != 1:
                return
            current = [
                self.result_for_index(i)
                for i in w.result_table.selectionModel().selectedRows()
            ]
            if current != records:
                if current:
                    self.metric_plot()
                return
            groups = {}
            for substance, metric, unit, version, x, y, identifier in rows:
                groups.setdefault(
                    f"{metric} ({unit}, v{version}) vs {substance}", []
                ).append((x, y, identifier))
            if not groups:
                w.result_metric_choice.clear()
                w.metric_groups = {}
                w.metric_rows = []
                w.saved_axes.clear()
                w.saved_axes.set_axis_off()
                w.saved_canvas.draw_idle()
                w.result_plot_hint.setText(
                    "No paired concentrations and objectives for these rows."
                )
                return
            previous = w.result_metric_choice.currentText()
            w.metric_groups = groups
            w.result_metric_choice.blockSignals(True)
            w.result_metric_choice.clear()
            w.result_metric_choice.addItems(sorted(groups))
            w.result_metric_choice.setCurrentIndex(
                max(0, w.result_metric_choice.findText(previous))
            )
            w.result_metric_choice.blockSignals(False)
            self.draw_selected_metric()

        w.run("metric-plot", fetch, draw)

    def draw_selected_metric(self):
        w = self.window
        key = w.result_metric_choice.currentText()
        groups = getattr(w, "metric_groups", {})
        if key not in groups:
            return
        w.mark_peaks.setEnabled(False)
        w.result_plot_hint.setText(
            "Showing "
            + key
            + ". Switch Plot to measurement curves to restore the original data."
        )
        w.saved_axes.clear()
        w.saved_axes.set_axis_on()
        w.metric_rows = groups[key]
        w.metric_label = key
        x, y, _ = zip(*w.metric_rows, strict=True)
        w.saved_axes.scatter(x, y)
        w.saved_axes.set_xlabel("Concentration (mol/L)")
        w.saved_axes.set_ylabel(key.split(" vs ")[0])
        w.saved_canvas.draw_idle()
        w.loaded_note.setText(f"{len(x)} selected measurement(s)")

    def export_bundle(self):
        w = self.window
        import csv
        import io
        import json
        import os
        import tempfile
        import zipfile
        from pathlib import Path

        metric_view = w.result_plot_mode.currentIndex() == 1
        if (metric_view and not w.metric_rows) or (
            not metric_view and not w._last_measurement
        ):
            w.message.setText("Load curves or plot a concentration series first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            w, "Export analysis bundle", "analysis.zip", "ZIP (*.zip)"
        )
        if not path:
            return
        destination = Path(path)
        try:
            with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
                archive = Path(temp) / "bundle.zip"
                with zipfile.ZipFile(
                    archive, "w", compression=zipfile.ZIP_DEFLATED
                ) as out:
                    image = io.BytesIO()
                    w.saved_canvas.figure.savefig(image, format="png", dpi=150)
                    out.writestr("figure.png", image.getvalue())
                    stream = io.StringIO(newline="")
                    writer = csv.writer(stream)
                    if metric_view:
                        writer.writerow(
                            ["concentration_mol_l", w.metric_label, "measurement_id"]
                        )
                        writer.writerows(w.metric_rows)
                        metadata: dict[str, Any] = {"analysis": w.metric_label}
                    else:
                        writer.writerow(["session", "series", "x", "current_uA"])
                        metadata = {
                            "sessions": [
                                {
                                    "file": m.file_name,
                                    "method": m.measurement_type,
                                    "points": m.point_count,
                                }
                                for m in w.loaded_curves
                            ]
                        }
                        for m in w.loaded_curves:
                            for series in m.series:
                                writer.writerows(
                                    (m.file_name, series.label, x, y)
                                    for x, y in zip(
                                        series.x_values, series.currents_ua, strict=True
                                    )
                                )
                    out.writestr("data.csv", stream.getvalue())
                    from storage.provenance import provenance

                    selected = [
                        self.result_for_index(i)
                        for i in w.result_table.selectionModel().selectedRows()
                    ]
                    if metric_view:
                        ids = {row[2] for row in w.metric_rows}
                        selected = [
                            (r, m) for r, m in selected if m.measurement_id in ids
                        ]
                    metadata["experiments"] = provenance(w.client.root, selected)
                    metadata["simulation"] = w.client.info["simulation"]
                    metadata["volume_provenance"] = (
                        "Commanded values are not measured delivery"
                    )
                    out.writestr("metadata.json", json.dumps(metadata, indent=2))
                os.replace(archive, destination)
            w.message.setText("Exported analysis bundle.")
        except (OSError, ValueError) as error:
            w.message.setText(str(error))

    def repeat_result(self):
        w = self.window
        from ui.qt.history import repeat

        try:
            run, _ = self.selected_result()
            repeat(w, run)
        except (KeyError, ValueError, RuntimeError) as error:
            w.message.setText(str(error))

    def reuse_method(self):
        w = self.window
        try:
            run, _ = self.selected_result()
        except ValueError as error:
            w.message.setText(str(error))
            return
        w.run(
            "reuse",
            lambda: w.client.experiment.saved_protocol_for_run(run),
            self.adopt_protocol,
        )

    def adopt_protocol(self, p):
        w = self.window
        w.method.adopt(p.measurement_settings)
        w.workflow.setCurrentIndex(p.workflow_kind == "continuous_flow")
        w.count.setValue(p.measurement_count)
        w.inlet_rpm.setValue(p.inlet_aspiration_rpm or p.handling_rpm)
        w.line_rinse.setValue(p.source_line_additional_rinse_volume_ml)
        w.handling.setValue(p.handling_rpm)
        w.approach.setValue(p.approach_rpm)
        w.flow.setValue(p.flow_rpm or 1)
        w.water.setCurrentIndex(w.water.findData(p.water_distribution))
        w.rinse.setValue(p.mixing_rinse_volume_ml)
        w.cycles.setValue(p.mixing_rinse_cycles)
        w.cell_rinse.setValue(p.flow_cell_rinse_through_volume_ml)
        if p.between_measurement_displacement_volume_ml:
            w.displacement.setValue(p.between_measurement_displacement_volume_ml)
        w.invalidate_plan()
        w.go(2)

    def load_objectives(self, *args):
        w = self.window
        try:
            _, m = self.selected_result()
        except ValueError:
            return

        def display(items):
            try:
                _, current = self.selected_result()
            except ValueError:
                return
            if current.measurement_id != m.measurement_id:
                self.load_objectives()
                return
            w.objective_model.replace(
                [
                    [
                        i.metric_name,
                        i.value,
                        i.unit,
                        i.standard_error,
                        i.analysis_version,
                    ]
                    for i in items
                ]
            )

        w.run(
            "objectives",
            lambda: w.client.experiment.current_measurement_objectives(
                measurement_id=m.measurement_id
            ),
            display,
        )

    def browse_sessions(self):
        w = self.window

        def choose(items):
            if not items:
                w.message.setText("No standalone measurements saved yet.")
                return
            labels = [f"{item.file_name}" for item in items]
            label, ok = QInputDialog.getItem(
                w, "Saved sessions", "Choose a measurement:", labels, 0, False
            )
            if ok:
                w.run(
                    "load-session",
                    lambda: w.client.emstat.load_saved_measurement(file_name=label),
                    self.show_loaded,
                )

        w.run("sessions", lambda: w.client.emstat.list_saved_measurements(), choose)

    def export_live(self):
        w = self.window
        if not any(len(x) for _, x, _ in w.plot_series.values()):
            w.message.setText("No live points to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            w, "Export displayed live data", "live.csv", "CSV (*.csv)"
        )
        if path:
            series = [
                (label, tuple(x), tuple(y)) for label, x, y in w.plot_series.values()
            ]
            self.write_curve_csv(path, series)

    def export_curve(self):
        w = self.window
        if w._last_measurement is None:
            w.message.setText("Load a saved curve before exporting.")
            return
        path, _ = QFileDialog.getSaveFileName(
            w, "Export loaded curve", "measurement.csv", "CSV (*.csv)"
        )
        if path:
            series = [
                (f"{m.file_name} · {s.label}", s.x_values, s.currents_ua)
                for m in w.loaded_curves
                for s in m.series
            ]
            self.write_curve_csv(path, series)

    def write_curve_csv(self, path, series):
        w = self.window
        import csv

        simulation = w.client.info["simulation"]

        def write():
            with atomic_open(path) as stream:
                writer = csv.writer(stream)
                writer.writerow(["series", "x", "current_uA", "simulation"])
                for label, x, y in series:
                    writer.writerows(
                        (label, a, b, simulation) for a, b in zip(x, y, strict=True)
                    )

        w.run(
            "export-csv",
            write,
            lambda _: w.message.setText("Curve exported to " + path),
        )
