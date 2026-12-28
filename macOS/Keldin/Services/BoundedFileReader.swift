import Darwin
import Foundation

enum BoundedFileReader {
    static func read(_ url: URL, maxBytes: Int) throws -> Data {
        guard url.isFileURL, maxBytes > 0, maxBytes < Int.max else { throw CocoaError(.fileReadInvalidFileName) }
        // Check the opened descriptor so a replacement path cannot change what we read.
        let descriptor = open(url.path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard descriptor >= 0 else { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
        let input = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
        defer { try? input.close() }
        var info = stat()
        guard fstat(descriptor, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
              info.st_size >= 0 else { throw CocoaError(.fileReadUnknown) }
        guard info.st_size <= maxBytes else { throw CocoaError(.fileReadTooLarge) }
        let data = try input.read(upToCount: Int(info.st_size) + 1) ?? Data()
        guard data.count == info.st_size else { throw CocoaError(.fileReadUnknown) }
        return data
    }
}
