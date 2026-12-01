import SwiftUI

// MARK: - Glassmorphism + BUBI Design System (iOS 26 Liquid Glass)
// Inspired by Web version: deep green gradient bg, glass cards, frosted controls
enum Theme {
    // Glass background gradient
    static let glassGradient = LinearGradient(
        colors: [
            Color(red: 7/255, green: 60/255, blue: 38/255),  // #073C26
            Color(red: 11/255, green: 78/255, blue: 50/255),  // #0B4E32
            Color(red: 6/255, green: 48/255, blue: 30/255),   // #06301E
        ],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    // Glass card surface
    static let glass = Color.white.opacity(0.12)
    static let glassBorder = Color.white.opacity(0.25)
    static let glassBlur: CGFloat = 20
    static let glassShadow = Color.black.opacity(0.35)
    static let glassRadius: CGFloat = 24

    // Accent
    static let green = Color(red: 45/255, green: 212/255, blue: 118/255)   // #2DD476
    static let greenSoft = Color(red: 45/255, green: 212/255, blue: 118/255).opacity(0.15)
    static let greenGlow = Color(red: 45/255, green: 212/255, blue: 118/255).opacity(0.3)

    // Text
    static let text = Color.white
    static let textMuted = Color.white.opacity(0.72)
    static let textSubtle = Color.white.opacity(0.5)

    // Legacy tokens (keep for backward compat, map to glass)
    static let ink = Color.white
    static let mint = Color(red: 45/255, green: 212/255, blue: 118/255).opacity(0.15)
    static let paper = Color(red: 7/255, green: 60/255, blue: 38/255)
    static let border = Color.white.opacity(0.2)

    // Orb glow
    static let orbInner = Color(red: 80/255, green: 240/255, blue: 150/255)
    static let orbOuter = Color(red: 30/255, green: 170/255, blue: 90/255)
}

// MARK: - Glass View Modifier
struct GlassModifier: ViewModifier {
    func body(content: Content) -> some View {
        content
            .background(Theme.glass)
            .background(Theme.glassBlur > 0 ? TransparentBlur(radius: Theme.glassBlur) : nil)
            .clipShape(RoundedRectangle(cornerRadius: Theme.glassRadius))
            .overlay(
                RoundedRectangle(cornerRadius: Theme.glassRadius)
                    .strokeBorder(Theme.glassBorder, lineWidth: 1)
            )
            .shadow(color: Theme.glassShadow, radius: 32, y: 8)
    }
}

// Transparent blur material for iOS 26+
struct TransparentBlur: UIViewRepresentable {
    let radius: CGFloat

    func makeUIView(context: Context) -> UIVisualEffectView {
        let view = UIVisualEffectView(effect: UIBlurEffect(style: .systemUltraThinMaterial))
        view.layer.cornerRadius = radius
        view.clipsToBounds = true
        return view
    }

    func updateUIView(_ uiView: UIVisualEffectView, context: Context) {
        uiView.effect = UIBlurEffect(style: .systemUltraThinMaterial)
    }
}

extension View {
    func glass() -> some View {
        modifier(GlassModifier())
    }
}