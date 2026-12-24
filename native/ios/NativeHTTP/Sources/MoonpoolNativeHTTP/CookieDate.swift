import Darwin

private let months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

/// The date of an `Expires` attribute (RFC 6265 section 5.1.1, C04 rule D5) in seconds
/// since 1970, or nil if it is none. The text is ASCII.
func parseCookieDate(_ text: String) -> Int? {
    var time: [Int]?
    var day: Int?
    var month: Int?
    var year: Int?
    // Each part of the date is the first token that has its form and is not taken by a part before it.
    for token in text.lowercased().split(whereSeparator: { !$0.isNumber && !$0.isLetter && $0 != ":" }) {
        if time == nil, let found = parseTime(token) {
            time = found
        } else if day == nil, let found = parseNumber(token, digits: 1...2) {
            day = found
        } else if month == nil, let found = months.firstIndex(of: String(token.prefix(3))) {
            month = found
        } else if year == nil, let found = parseNumber(token, digits: 2...4) {
            year = found
        }
    }
    guard let time, let day, let month, let year else { return nil }

    let fullYear = year < 70 ? year + 2000 : year < 100 ? year + 1900 : year
    guard fullYear >= 1601, time[0] < 24, time[1] < 60, time[2] < 60 else { return nil }
    var date = tm()
    date.tm_year = Int32(fullYear - 1900)
    date.tm_mon = Int32(month)
    date.tm_mday = Int32(day)
    date.tm_hour = Int32(time[0])
    date.tm_min = Int32(time[1])
    date.tm_sec = Int32(time[2])
    let seconds = timegm(&date)
    // `timegm` moves a day that the month does not have into another month.
    return date.tm_mday == Int32(day) ? seconds : nil
}

private func parseTime(_ token: Substring) -> [Int]? {
    let parts = token.split(separator: ":", maxSplits: 2, omittingEmptySubsequences: false)
    guard parts.count == 3, (parts[0] + parts[1]).allSatisfy(\.isNumber) else { return nil }
    let numbers = parts.compactMap { parseNumber($0, digits: 1...2) }
    return numbers.count == 3 ? numbers : nil
}

/// The number at the start of `token`, if it has as many digits. Anything else may follow.
private func parseNumber(_ token: Substring, digits: ClosedRange<Int>) -> Int? {
    let number = token.prefix(while: \.isNumber)
    return digits.contains(number.count) ? Int(number) : nil
}
