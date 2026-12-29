import SwiftUI

/// The way of a wire from an output to an input. A wire never runs behind another block, where it would look
/// as if it were connected to the ports of that block.
enum WireRoute {
    static func path(from start: CGPoint, to end: CGPoint, around blocks: [CGRect], lane: Int = 0) -> Path {
        if end.x - start.x > 24, !blocked(start, end, blocks) { return curve(from: start, to: end) }
        return polyline(points(from: start, to: end, around: blocks, lane: lane))
    }

    static func curve(from start: CGPoint, to end: CGPoint) -> Path {
        var path = Path()
        path.move(to: start)
        let bend = max(24, abs(end.x - start.x) / 2)
        path.addCurve(to: end, control1: CGPoint(x: start.x + bend, y: start.y), control2: CGPoint(x: end.x - bend, y: end.y))
        return path
    }

    /// Whether the plain curve between two ports would touch a block.
    private static func blocked(_ start: CGPoint, _ end: CGPoint, _ blocks: [CGRect]) -> Bool {
        let near = blocks.filter { $0.minX < end.x - 1 && $0.maxX > start.x + 1 && $0.maxY > min(start.y, end.y) - 4 && $0.minY < max(start.y, end.y) + 4 }
        if near.isEmpty { return false }
        let middle = (start.x + end.x) / 2
        return (1..<32).contains { step in
            let t = Double(step) / 32, u = 1 - t
            let x = u * u * u * start.x + 3 * u * t * middle + t * t * t * end.x
            let y = (u * u * u + 3 * u * u * t) * start.y + (3 * u * t * t + t * t * t) * end.y
            return near.contains { $0.insetBy(dx: 1, dy: -4).contains(CGPoint(x: x, y: y)) }
        }
    }

    /// Straight parts: out of the port, along a free row between the blocks, and into the other port.
    /// Wires of different outputs use different lanes so that they do not lie on each other.
    static func points(from start: CGPoint, to end: CGPoint, around blocks: [CGRect], lane: Int = 0) -> [CGPoint] {
        let step = Double(lane % 5) * 4, out = start.x + 12 + step, into = end.x - 12 - step
        let left = min(out, into), right = max(out, into)
        let near = blocks.filter { $0.minX < right + 1 && $0.maxX > left - 1 }
        let edges = near.flatMap { block -> [Double] in [block.minY - 6 - step, block.maxY + 6 + step] }
        let rows: [Double] = [start.y, end.y] + edges
        func cost(_ row: Double) -> Double {
            let parts = [box(out, out, start.y, row), box(left, right, row, row), box(into, into, row, end.y)]
            let hits = near.reduce(0) { sum, block in sum + parts.filter { $0.intersects(block.insetBy(dx: 0, dy: -2)) }.count }
            return Double(hits) * 100_000 + abs(row - start.y) + abs(row - end.y)
        }
        let row = rows.min { cost($0) < cost($1) } ?? start.y
        return [start, CGPoint(x: out, y: start.y), CGPoint(x: out, y: row), CGPoint(x: into, y: row), CGPoint(x: into, y: end.y), end]
    }

    private static func box(_ x1: Double, _ x2: Double, _ y1: Double, _ y2: Double) -> CGRect {
        CGRect(x: min(x1, x2), y: min(y1, y2), width: max(abs(x2 - x1), 0.5), height: max(abs(y2 - y1), 0.5))
    }

    private static func polyline(_ points: [CGPoint]) -> Path {
        var path = Path()
        path.move(to: points[0])
        for (corner, next) in zip(points.dropFirst(), points.dropFirst(2)) where corner != next {
            let last = path.currentPoint ?? points[0]
            let radius = min(7, hypot(corner.x - last.x, corner.y - last.y) / 2, hypot(next.x - corner.x, next.y - corner.y) / 2)
            if radius > 0.5 { path.addArc(tangent1End: corner, tangent2End: next, radius: radius) } else { path.addLine(to: corner) }
        }
        path.addLine(to: points[points.count - 1])
        return path
    }
}
