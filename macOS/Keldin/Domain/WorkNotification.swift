import Foundation

struct WorkNotificationContent: Equatable {
    let title: String
    let body: String
}

enum WorkNotification {
    case paperStarted(subject: String, paper: String)
    case paperReady
    case paperFailed
    case modelStarted(model: String)
    case modelReady(model: String)
    case modelFailed
    case mlxStarted
    case mlxReady
    case mlxFailed

    func content(language: String) -> WorkNotificationContent {
        func text(_ resource: LocalizedStringResource) -> String {
            InterfaceText.resolve(resource, language: language)
        }
        switch self {
        case let .paperStarted(subject, paper):
            return WorkNotificationContent(title: text("Creating your paper"), body: "\(subject) · \(paper)")
        case .paperReady:
            return WorkNotificationContent(title: text("Your paper is ready"), body: text("Open Documents in Keldin to view the PDFs."))
        case .paperFailed:
            return WorkNotificationContent(title: text("Couldn’t create the paper"), body: text("Open Keldin for details."))
        case let .modelStarted(model):
            return WorkNotificationContent(title: text("Downloading model"), body: text("Ollama is downloading \(model)."))
        case let .modelReady(model):
            return WorkNotificationContent(title: text("Model ready"), body: text("\(model) is available in Ollama."))
        case .modelFailed:
            return WorkNotificationContent(title: text("Couldn’t download the model"), body: text("Open Keldin for details."))
        case .mlxStarted:
            return WorkNotificationContent(title: text("Setting up Apple MLX"), body: text("Keldin is preparing the selected local model."))
        case .mlxReady:
            return WorkNotificationContent(title: text("Apple MLX ready"), body: text("The selected model is ready for local generation."))
        case .mlxFailed:
            return WorkNotificationContent(title: text("Apple MLX setup needs attention"), body: text("Open Keldin for details."))
        }
    }
}
