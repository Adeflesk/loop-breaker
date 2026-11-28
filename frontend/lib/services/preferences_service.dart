import 'package:shared_preferences/shared_preferences.dart';

/// Centralizes browser/device preference access so screens and widgets do not
/// scatter raw SharedPreferences keys across UI code.
class PreferencesService {
  static const _valuesKey = 'user_values';
  static const _identityStatementKey = 'identity_statement';
  static const _reminderTimeKey = 'daily_practice_reminder_time';
  static const _envAuditTargetLoopKey = 'env_audit_target_loop';
  static const _envAuditCheckedItemsKey = 'env_audit_checked_items';
  static const _envAuditCustomStepKey = 'env_audit_custom_step';

  static Future<List<String>> getUserValues() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getStringList(_valuesKey) ?? <String>[];
  }

  static Future<String> getIdentityStatement() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_identityStatementKey) ?? '';
  }

  static Future<void> saveUserProfileLocal({
    required List<String> values,
    required String identityStatement,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(_valuesKey, values);
    await prefs.setString(_identityStatementKey, identityStatement);
  }

  static Future<String?> getReminderTime() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_reminderTimeKey);
  }

  static Future<void> saveReminderTime(String time) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_reminderTimeKey, time);
  }

  static Future<Map<String, dynamic>> getSavedEnvironmentAudit() async {
    final prefs = await SharedPreferences.getInstance();
    return {
      'target_loop': prefs.getString(_envAuditTargetLoopKey),
      'checked_items': prefs.getStringList(_envAuditCheckedItemsKey),
      'custom_step': prefs.getString(_envAuditCustomStepKey),
    };
  }

  static Future<void> saveEnvironmentAuditLocal({
    required String targetLoop,
    required List<String> checkedItems,
    required String customStep,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_envAuditTargetLoopKey, targetLoop);
    await prefs.setStringList(_envAuditCheckedItemsKey, checkedItems);
    await prefs.setString(_envAuditCustomStepKey, customStep);
  }
}
