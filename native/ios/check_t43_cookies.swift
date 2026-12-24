import Foundation
import MoonpoolNativeHTTP

/// For check_t43_cookies.py: reads the cases from standard input and prints what the jar did with them.
@main
enum CheckCookies {
    static func main() throws {
        let list = try Data(contentsOf: URL(filePath: CommandLine.arguments[1]))
        let cases = try JSONSerialization.jsonObject(with: FileHandle.standardInput.readToEnd()!)
        let results = CookieReplay.run(cases as! [[String: Any]], PublicSuffixList(list)!)
        try FileHandle.standardOutput.write(contentsOf: JSONSerialization.data(withJSONObject: results))
    }
}
