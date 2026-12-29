import Charts
import SwiftUI

extension Color {
    /// The colours of the trend in their fixed order, for a light and a dark background.
    /// The order keeps neighbours apart also for colour-blind readers. Names and values are always shown beside the lines.
    static let series: [Color] = [(0x257de0, 0x338ced), (0xf47230, 0xe76624), (0x00b894, 0x00a888), (0xf2a600, 0xd28e05), (0xee7fac, 0xe24d8b), (0x008a17, 0x0aac23)].map(adaptive)
    /// Values of a running trial as text.
    static let reading = adaptive(light: 0x0b5cd5, dark: 0x5aa9ff)

    static func adaptive(light: Int, dark: Int) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let hex = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? dark : light
            let parts = [16, 8, 0].map { CGFloat(hex >> $0 & 255) / 255 }
            return NSColor(srgbRed: parts[0], green: parts[1], blue: parts[2], alpha: 1)
        })
    }
}

/// Values over simulated time. Each unit has its own scale, and every on/off point its own lane.
struct TrendPanel: View {
    struct Plot: Identifiable {
        let id, unit: String
        let binary: Bool
        var tracks: [DesignSession.Track]

        var range: ClosedRange<Double> {
            if binary { return 0...1 }
            let values = tracks.flatMap(\.points).map { Double($0.y) }
            let low = values.min() ?? 0, high = values.max() ?? 1
            let room = max((high - low) * 0.06, 0.05)
            return (low - room)...(high + room)
        }
    }
    @ObservedObject var design: DesignSession
    @State private var cursor: Double?

    static func plots(_ design: DesignSession) -> [Plot] {
        var result = [Plot]()
        for track in design.tracks {
            let (binary, unit) = design.measure(track.id)
            if !binary, let index = result.firstIndex(where: { !$0.binary && $0.unit == unit }) { result[index].tracks.append(track) }
            else { result.append(Plot(id: binary ? track.id : "unit " + unit, unit: unit, binary: binary, tracks: [track])) }
        }
        return result
    }

    var body: some View {
        if design.tracks.isEmpty {
            PanelNote("Select a block or a point and press its chart symbol. The trend shows at most six at a time.")
        } else {
            let last = design.tracks.compactMap { $0.points.last?.x }.max() ?? 0, first = design.tracks.compactMap { $0.points.first?.x }.min() ?? 0
            HStack(alignment: .top, spacing: 14) {
                if last > first {
                    let plots = Self.plots(design)
                    ScrollView {
                        VStack(spacing: 6) {
                            ForEach(plots) { plot in
                                TrendChart(plot: plot, origin: design.origin, span: Double(first)...Double(last), labels: !plot.binary || plot.id == plots.last?.id, cursor: $cursor)
                            }
                        }.padding(.vertical, 8)
                    }
                } else { PanelNote("Run the simulation to draw the trend.") }
                table(at: cursor ?? Double(last))
            }.padding(.leading, 12)
        }
    }

    /// The names with the values at the cursor or at the end. It is the legend and the table of the trend.
    private func table(at second: Double) -> some View {
        ScrollView {
            Grid(alignment: .leading, horizontalSpacing: 10, verticalSpacing: 6) {
                GridRow {
                    Text(design.origin.addingTimeInterval(second).formatted(TrendChart.clock(seconds: true))).monospacedDigit().gridCellColumns(2)
                    Text(cursor == nil ? "Now" : "Then").gridColumnAlignment(.trailing)
                    Text("Lowest").gridColumnAlignment(.trailing)
                    Text("Highest").gridColumnAlignment(.trailing)
                    Text("")
                }.font(.caption).foregroundStyle(.secondary)
                ForEach(design.tracks) { track in row(track, at: second) }
            }.padding(10)
        }.frame(width: 400)
    }

    private func row(_ track: DesignSession.Track, at second: Double) -> some View {
        let kind = design.measure(track.id), values = track.points.map { Double($0.y) }
        return GridRow {
            Capsule().fill(Color.series[track.slot]).frame(width: 16, height: 3)
            Button(track.id) { design.reveal(track.id) }.buttonStyle(.plain).lineLimit(1).truncationMode(.middle).frame(maxWidth: 150, alignment: .leading)
            Text(text(track.value(at: second), kind)).bold()
            Text(text(values.min(), kind))
            Text(text(values.max(), kind))
            Button { design.watch(track.id) } label: { Image(systemName: "xmark") }.buttonStyle(.borderless).help("Remove from the trend")
        }.font(.callout.monospacedDigit())
    }

    private func text(_ value: Double?, _ kind: (binary: Bool, unit: String)) -> String {
        guard let value else { return "–" }
        if kind.binary { return value == 0 ? "Off" : "On" }
        return value.figure() + (kind.unit.isEmpty ? "" : " " + kind.unit)
    }
}

private struct TrendChart: View {
    let plot: TrendPanel.Plot
    let origin: Date
    let span: ClosedRange<Double>
    let labels: Bool
    @Binding var cursor: Double?

    /// The clock of the trial. It has no time zone, so it is shown as it is.
    static func clock(seconds: Bool) -> Date.VerbatimFormatStyle {
        let zone = TimeZone(secondsFromGMT: 0)!, calendar = Calendar(identifier: .gregorian)
        return seconds
            ? .verbatim("\(hour: .twoDigits(clock: .twentyFourHour, hourCycle: .zeroBased)):\(minute: .twoDigits):\(second: .twoDigits)", timeZone: zone, calendar: calendar)
            : .verbatim("\(hour: .twoDigits(clock: .twentyFourHour, hourCycle: .zeroBased)):\(minute: .twoDigits)", timeZone: zone, calendar: calendar)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(plot.binary ? plot.id : plot.unit.isEmpty ? "No unit" : plot.unit).font(.caption2).foregroundStyle(.secondary)
            Chart {
                ForEach(plot.tracks) { track in line(track) }
                if let cursor { RuleMark(x: .value("Time", date(cursor))).foregroundStyle(.secondary).lineStyle(StrokeStyle(lineWidth: 1)) }
            }
            .chartLegend(.hidden)
            .chartXScale(domain: date(span.lowerBound)...date(span.upperBound))
            .chartYScale(domain: plot.range)
            .chartXAxis { times }
            .chartYAxis { values }
            .chartOverlay { proxy in GeometryReader { place in pointer(proxy, place) } }
            .frame(height: (plot.binary ? 34 : 116) + (labels ? 18 : 0))
        }.environment(\.timeZone, TimeZone(secondsFromGMT: 0)!)
    }

    private func date(_ second: Double) -> Date { origin.addingTimeInterval(second) }

    @ChartContentBuilder private func line(_ track: DesignSession.Track) -> some ChartContent {
        let points = track.thinned()
        ForEach(points.indices, id: \.self) { index in
            LineMark(x: .value("Time", date(points[index].x)), y: .value("Value", Double(points[index].y)), series: .value("Point", track.id))
                .interpolationMethod(plot.binary ? .stepEnd : .linear)
        }
        .foregroundStyle(Color.series[track.slot])
        .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
    }

    @AxisContentBuilder private var times: some AxisContent {
        AxisMarks(values: .automatic(desiredCount: 6)) { _ in
            AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5)).foregroundStyle(Color(nsColor: .separatorColor))
            if labels { AxisValueLabel(format: Self.clock(seconds: span.upperBound - span.lowerBound < 300)) }
        }
    }

    @AxisContentBuilder private var values: some AxisContent {
        AxisMarks(position: .leading, values: plot.binary ? .stride(by: 1) : .automatic(desiredCount: 4)) { mark in
            AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5)).foregroundStyle(Color(nsColor: .separatorColor))
            AxisValueLabel { Text(label(mark.as(Double.self) ?? 0)).monospacedDigit().frame(width: 38, alignment: .trailing) }
        }
    }

    private func label(_ value: Double) -> String {
        plot.binary ? (value == 1 ? "On" : "Off") : value.figure()
    }

    private func pointer(_ proxy: ChartProxy, _ place: GeometryProxy) -> some View {
        Rectangle().fill(.clear).contentShape(Rectangle()).onContinuousHover { phase in
            guard case .active(let point) = phase, let frame = proxy.plotFrame, let time: Date = proxy.value(atX: point.x - place[frame].minX) else {
                cursor = nil
                return
            }
            cursor = min(max(time.timeIntervalSince(origin), span.lowerBound), span.upperBound)
        }
    }
}
