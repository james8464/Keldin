// Manage only private recovery JSON. The backend keeps lock sidecars for waiters.
import Darwin
import Foundation

struct CheckpointPrivacy: Sendable, Equatable {
    private(set) var count = 0
    private(set) var bytes: Int64 = 0
    private(set) var stale = 0
    private(set) var removed = 0
    private(set) var incomplete = false

    static func scan(root: URL, removeStale: Bool = false, now: Date = Date()) -> Self {
        var summary = Self()
        let directory = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC
        let parent = open(root.path, directory)
        guard parent >= 0 else {
            summary.incomplete = errno != ENOENT
            return summary
        }
        defer { close(parent) }
        let cutoff = now.addingTimeInterval(-30 * 86_400).timeIntervalSince1970
        do {
            try summary.inspect(parent, root, cutoff: cutoff, removeStale: removeStale)
            // MLX uses one job folder per run. Ollama can resume across runs
            // and keeps its checkpoints directly inside Generation records.
            for job in try FileManager.default.contentsOfDirectory(atPath: root.path)
                where UUID(uuidString: job) != nil {
                let child = openat(parent, job, directory)
                guard child >= 0 else { continue }
                defer { close(child) }
                try summary.inspect(child, root.appendingPathComponent(job), cutoff: cutoff, removeStale: removeStale)
            }
        } catch {
            summary.incomplete = true
        }
        return summary
    }

    private mutating func inspect(_ parent: Int32, _ root: URL, cutoff: TimeInterval, removeStale: Bool) throws {
        let folder = ".keldin-checkpoints"
        let directory = openat(parent, folder, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard directory >= 0 else {
            if errno != ENOENT { incomplete = true }
            return
        }
        defer { close(directory) }
        let pattern = #"^(?:[a-z0-9-]{1,48}\.)?[a-z0-9_]+-paper-[a-zA-Z0-9.-]+-[0-9a-f]{20}\.json$"#
        for name in try FileManager.default.contentsOfDirectory(atPath: root.appendingPathComponent(folder).path)
            where name.hasSuffix(".json") && name.range(of: pattern, options: .regularExpression) != nil {
            var info = stat()
            guard fstatat(directory, name, &info, AT_SYMLINK_NOFOLLOW) == 0,
                  (info.st_mode & S_IFMT) == S_IFREG, info.st_nlink == 1 else { continue }
            let modified = Double(info.st_mtimespec.tv_sec) + Double(info.st_mtimespec.tv_nsec) / 1e9
            if modified < cutoff {
                if removeStale && Self.remove(name, in: directory, original: info) {
                    removed += 1
                    continue
                }
                stale += 1
            }
            count += 1
            bytes += info.st_size
        }
    }

    private static func lockFile(_ name: String, in directory: Int32) -> Int32? {
        let handle = openat(directory, name, O_RDWR | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard handle >= 0 else { return nil }
        var info = stat()
        guard fstat(handle, &info) == 0, info.st_nlink == 1, (info.st_mode & S_IFMT) == S_IFREG,
              flock(handle, LOCK_EX | LOCK_NB) == 0 else {
            close(handle)
            return nil
        }
        return handle
    }

    private static func remove(_ name: String, in directory: Int32, original: stat) -> Bool {
        // Match assessment_checkpoints.py's job then file lock order. Never
        // wait on an active writer or create a missing lock during cleanup.
        guard let job = lockFile(name + ".job.lock", in: directory) else { return false }
        defer { close(job) }
        guard let file = lockFile(name + ".lock", in: directory) else { return false }
        defer { close(file) }
        var current = stat()
        guard fstatat(directory, name, &current, AT_SYMLINK_NOFOLLOW) == 0,
              current.st_ino == original.st_ino, current.st_dev == original.st_dev,
              current.st_nlink == 1, (current.st_mode & S_IFMT) == S_IFREG,
              current.st_mtimespec.tv_sec == original.st_mtimespec.tv_sec,
              current.st_mtimespec.tv_nsec == original.st_mtimespec.tv_nsec else { return false }
        return unlinkat(directory, name, 0) == 0
    }
}
