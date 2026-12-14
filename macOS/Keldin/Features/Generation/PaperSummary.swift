import SwiftUI

/// A cover for the selected route. This is a summary, never a rendered PDF.
struct PaperSummary: View {
    let board: ExamBoardOption
    let paper: PaperOption
    let preview: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            cover
                .frame(maxWidth: 224)
                .padding(.horizontal, 12)
                .padding(.vertical, 14)
                .frame(maxWidth: .infinity)
            Divider()
            VStack(alignment: .leading, spacing: 14) {
                Text("Included files")
                    .font(.headline)
                PaperContents(paper: paper)
            }
            Label {
                if preview {
                    Text("Sample questions are for layout checks only.")
                } else {
                    Text("Review the questions and mark scheme before sharing.")
                }
            } icon: {
                Image(systemName: "info.circle")
            }
            .font(.callout)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var cover: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text(board.shortTitle)
                    .font(.headline)
                Spacer()
                Text("A-level")
                    .font(.subheadline)
            }
            .foregroundStyle(Color("ForegroundAccent"))
            Divider()
            VStack(alignment: .leading, spacing: 6) {
                Text(LocalizedStringKey(board.subjectTitle))
                    .font(.system(.title, design: .serif, weight: .semibold))
                Text(LocalizedStringKey(paper.title))
                    .font(.headline)
                Text(LocalizedStringKey(paper.detail))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 16)
            HStack(alignment: .bottom) {
                Image(systemName: board.systemImage)
                    .font(.title)
                    .foregroundStyle(Color("ForegroundAccent"))
                Spacer()
                Text(preview ? "Layout preview" : "Unofficial practice")
                    .font(.caption.weight(.medium))
                    .multilineTextAlignment(.trailing)
            }
        }
        .frame(minHeight: 232, alignment: .leading)
        .padding(18)
        .background(.background)
        .overlay(alignment: .top) {
            Rectangle().fill(Color("ControlAccent")).frame(height: 4)
        }
        .overlay { Rectangle().strokeBorder(.primary.opacity(0.12)) }
        .background { backingSheet(1) }
        .background { backingSheet(2) }
        .shadow(color: .black.opacity(0.10), radius: 5, y: 3)
        .accessibilityElement(children: .combine)
    }

    private func backingSheet(_ depth: CGFloat) -> some View {
        Rectangle().fill(.background)
            .overlay { Rectangle().strokeBorder(.primary.opacity(0.12)) }
            .rotationEffect(.degrees(Double(depth) * 2.5))
            .offset(x: depth * 2, y: depth * 2)
    }
}

struct PaperContents: View {
    let paper: PaperOption

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ForEach(paper.includedRoles, id: \.self) { role in
                Label {
                    Text(GeneratedFile.titleResource(for: role))
                } icon: {
                    Image(systemName: GeneratedFile.symbol(for: role))
                        .foregroundStyle(Color("ForegroundAccent"))
                        .frame(width: 18)
                }
            }
        }
    }
}

extension PaperOption {
    var includedRoles: [String] {
        let order = [
            "question_paper", "mark_scheme", "source_booklet", "preliminary_material",
            "electronic_answer_document", "skeleton_program", "data_file",
        ]
        return order.filter(outputRoles.contains)
    }
}
