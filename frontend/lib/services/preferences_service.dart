import 'package:shared_preferences/shared_preferences.dart';

/// Centralizes browser/device preference access so screens do not directly
/// scatter raw SharedPreferences keys across UI code.
class PreferencesService {
  static const _valuesKey = 'user_values';
  static const _identityStatementKey = 'identity_statement';

  static Future<List<String>> getUserValues() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getStringList(_valuesKey) ?? <String>[];
  }

  static Future<String> getIdentityStatement() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_identityStatementKey) ?? '';
  }
}
