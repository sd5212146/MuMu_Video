// MuMuVideo Switch - i18n (Chinese-as-key lookup, English table, fallback to Chinese).
// Mirrors h700/core/i18n.py: TR("zh-key") returns the English string when the language
// is English, otherwise (or when a key is missing) returns the Chinese unchanged, so a
// missing translation degrades to Chinese rather than blank/key text.
#ifndef MUMU_I18N_H
#define MUMU_I18N_H

void        i18n_set_lang(int idx);   // 0 = Chinese, 1 = English
int         i18n_lang(void);
const char* TR(const char* zh);       // translate a static literal / format string

#endif
