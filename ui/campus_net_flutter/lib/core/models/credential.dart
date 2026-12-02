/// 登录凭证。
class Credential {
  final String school;
  final String account;
  final String password;
  final bool autoLogin;

  const Credential({
    required this.school,
    required this.account,
    required this.password,
    this.autoLogin = false,
  });

  Credential copyWith({
    String? school,
    String? account,
    String? password,
    bool? autoLogin,
  }) =>
      Credential(
        school: school ?? this.school,
        account: account ?? this.account,
        password: password ?? this.password,
        autoLogin: autoLogin ?? this.autoLogin,
      );
}
