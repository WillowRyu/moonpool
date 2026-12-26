# Shared native files

Files that the Android and the iOS library package unchanged.

| File | Source | Licence |
| --- | --- | --- |
| `assets/moonpool/public_suffix_list.dat` | [publicsuffix/list](https://github.com/publicsuffix/list) at commit `3db7776283b0874634fea8b01168f785360d64f2`, unmodified. SHA-256 `22dd3a3a2bca93a9542e65998b301c751339af72681d5f47378eb355face16bc` | MPL-2.0, as its first lines say |

The Public Suffix List decides which `Domain` attributes a service's cookie may
have. The [cookie profile](../../docs/native-cookie-c04-profile.md) of SPEC §6.5
names this revision, and the libraries refuse a file with another hash, so a
newer list needs a new version of the profile.
