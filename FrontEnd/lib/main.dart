import 'package:flutter/material.dart';
import 'package:dio/dio.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'pages/workspace_home_page.dart';
import 'services/api_service.dart';

const _ink = Color(0xFF1D1D1F);
const _muted = Color(0xFF77777C);
const _line = Color(0xFFE5E5E7);
const _canvas = Color(0xFFF7F7F7);
const _accent = Color(0xFF262626);

void main() => runApp(const GocaseApp());

Future<void> _logoutFromWorkspace(BuildContext context) async {
  final confirmed = await ApiService.instance.logout();
  if (!context.mounted) return;
  if (!confirmed) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text(
          'Локальный выход выполнен, серверный отзыв не подтверждён',
        ),
      ),
    );
  }
  Navigator.of(context).pushAndRemoveUntil(
    MaterialPageRoute<void>(builder: (_) => const LoginPage()),
    (_) => false,
  );
}

class GocaseApp extends StatelessWidget {
  const GocaseApp({super.key});

  @override
  Widget build(BuildContext context) {
    final scheme = ColorScheme.fromSeed(
      seedColor: _accent,
      brightness: Brightness.light,
      surface: Colors.white,
    );
    return MaterialApp(
      title: 'Gocase',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: scheme,
        scaffoldBackgroundColor: _canvas,
        fontFamily: 'Arial',
        textTheme: const TextTheme(
          bodyMedium: TextStyle(color: _ink, fontSize: 14),
          bodySmall: TextStyle(color: _muted, fontSize: 12),
          titleLarge: TextStyle(
            color: _ink,
            fontSize: 25,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.5,
          ),
          titleMedium: TextStyle(
            color: _ink,
            fontSize: 16,
            fontWeight: FontWeight.w600,
          ),
        ),
        inputDecorationTheme: InputDecorationTheme(
          filled: true,
          fillColor: Colors.white,
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 14,
            vertical: 13,
          ),
          hintStyle: const TextStyle(color: _muted, fontSize: 13),
          border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(11),
            borderSide: const BorderSide(color: _line),
          ),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(11),
            borderSide: const BorderSide(color: _line),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(11),
            borderSide: const BorderSide(color: _accent, width: 1.4),
          ),
        ),
      ),
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('ru'), Locale('en')],
      home: const SessionGate(),
    );
  }
}

class SessionGate extends StatefulWidget {
  const SessionGate({super.key});
  @override
  State<SessionGate> createState() => _SessionGateState();
}

class _SessionGateState extends State<SessionGate> {
  late Future<UserProfile?> _session = ApiService.instance.restoreSession();
  @override
  Widget build(BuildContext context) => FutureBuilder<UserProfile?>(
    future: _session,
    builder: (context, result) {
      if (result.connectionState != ConnectionState.done) {
        return const Scaffold(body: Center(child: CircularProgressIndicator()));
      }
      if (result.hasError) {
        return Scaffold(
          body: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Text(
                  'Не удалось проверить сессию. Проверьте соединение с сервером.',
                ),
                TextButton(
                  onPressed: () => setState(() {
                    _session = ApiService.instance.restoreSession();
                  }),
                  child: const Text('Повторить'),
                ),
              ],
            ),
          ),
        );
      }
      final profile = result.data;
      return profile == null
          ? const LoginPage()
          : WorkspaceHomePage(profile: profile, onLogout: _logoutFromWorkspace);
    },
  );
}

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final _login = TextEditingController();
  final _password = TextEditingController();
  final _fullName = TextEditingController();

  bool _registerMode = false;
  bool _loading = false;
  bool _hidePassword = true;

  String? _error;

  @override
  void dispose() {
    _login.dispose();
    _password.dispose();
    _fullName.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_loading) return;
    final email = _login.text.trim();
    final password = _password.text;
    if (email.isEmpty || password.isEmpty) {
      setState(() => _error = 'Заполните email и пароль');
      return;
    }
    if (_registerMode && password.length < 8) {
      setState(() => _error = 'Пароль должен содержать не менее 8 символов');
      return;
    }
    final api = ApiService.instance;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      if (_registerMode) {
        final name = _fullName.text.trim();
        await api.register(
          email: email,
          password: password,
          fullName: name.isEmpty ? null : name,
        );
        if (!mounted) return;
        // Если автоматический вход не удастся, можно повторить только вход.
        setState(() => _registerMode = false);
      }
      final profile = await api.login(email, password);

      if (!mounted) return;

      Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(
          builder: (_) => WorkspaceHomePage(
            profile: profile,
            onLogout: _logoutFromWorkspace,
          ),
        ),
      );
    } on DioException catch (e) {
      if (!mounted) return;
      final data = e.response?.data;
      final detail = data is Map ? data['detail'] : null;
      String message;
      if (detail == 'REGISTER_USER_ALREADY_EXISTS') {
        message = 'Пользователь с таким email уже существует';
      } else if (detail == 'LOGIN_BAD_CREDENTIALS' ||
          detail == 'LOGIN_USER_NOT_VERIFIED') {
        message = 'Не удалось войти: проверьте email, пароль и статус аккаунта';
      } else if (e.response?.statusCode == 422) {
        message = 'Проверьте формат email и заполнение полей';
      } else if (e.response == null) {
        message =
            'Не удалось связаться с сервером. Проверьте, запущен ли backend';
      } else {
        message = 'Ошибка сервера (${e.response?.statusCode})';
      }
      setState(() => _error = message);
    } catch (_) {
      if (mounted) {
        setState(() => _error = 'Не удалось обработать ответ сервера');
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _checkConnection() async {
    try {
      await ApiService.instance.healthCheck();
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Backend доступен')));
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Backend недоступен. Проверьте сервер и CORS'),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: LayoutBuilder(
        builder: (context, constraints) {
          final wide = constraints.maxWidth > 820;
          return Row(
            children: [
              if (wide)
                Expanded(
                  child: Container(
                    margin: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: const Color(0xFF202020),
                      borderRadius: BorderRadius.circular(25),
                    ),
                    child: Stack(
                      children: [
                        Positioned(
                          right: -80,
                          top: -110,
                          child: _GlowOrb(size: 360, color: Colors.white),
                        ),
                        Positioned(
                          left: 54,
                          top: 50,
                          child: Row(
                            children: [
                              const Text(
                                'gocase',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontWeight: FontWeight.w700,
                                  fontSize: 21,
                                  letterSpacing: -0.5,
                                ),
                              ),
                            ],
                          ),
                        ),
                        Positioned(
                          left: 58,
                          right: 50,
                          bottom: 70,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text(
                                'Все важное —\nв одном месте.',
                                style: TextStyle(
                                  color: Colors.white,
                                  height: 1.08,
                                  fontSize: 43,
                                  fontWeight: FontWeight.w700,
                                  letterSpacing: -1.3,
                                ),
                              ),
                              const SizedBox(height: 18),
                              Text(
                                'Заметки, документы и идеи, собранные в удобное рабочее пространство.',
                                style: TextStyle(
                                  color: Colors.white.withValues(alpha: .68),
                                  fontSize: 15,
                                  height: 1.55,
                                ),
                              ),
                            ],
                          ),
                        ),
                        Positioned(
                          right: 54,
                          bottom: 70,
                          child: Icon(
                            Icons.auto_awesome_rounded,
                            size: 140,
                            color: Colors.white.withValues(alpha: .08),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              Expanded(
                child: Center(
                  child: SingleChildScrollView(
                    padding: EdgeInsets.symmetric(
                      horizontal: wide ? 56 : 28,
                      vertical: 32,
                    ),
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 390),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (!wide) ...[
                            Row(
                              children: [
                                const Text(
                                  'gocase',
                                  style: TextStyle(
                                    fontSize: 22,
                                    fontWeight: FontWeight.w700,
                                    color: _ink,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 50),
                          ],
                          Text(
                            _registerMode
                                ? 'Создать аккаунт'
                                : 'С возвращением',
                            style: const TextStyle(
                              fontSize: 28,
                              fontWeight: FontWeight.w700,
                              letterSpacing: -.7,
                              color: _ink,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            _registerMode
                                ? 'Зарегистрируйтесь в Gocase'
                                : 'Войдите, чтобы продолжить работу',
                            style: const TextStyle(color: _muted, fontSize: 14),
                          ),
                          const SizedBox(height: 34),
                          if (_registerMode) ...[
                            const _FieldLabel('Имя (необязательно)'),
                            const SizedBox(height: 8),
                            TextField(
                              controller: _fullName,
                              enabled: !_loading,
                              textInputAction: TextInputAction.next,
                              decoration: const InputDecoration(
                                hintText: 'Ваше имя',
                              ),
                            ),
                            const SizedBox(height: 19),
                          ],
                          const _FieldLabel('Email'),
                          const SizedBox(height: 8),
                          TextField(
                            controller: _login,
                            enabled: !_loading,
                            keyboardType: TextInputType.emailAddress,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              hintText: 'name@example.com',
                              prefixIcon: Icon(Icons.email_outlined),
                            ),
                          ),
                          const SizedBox(height: 19),
                          const _FieldLabel('Пароль'),
                          const SizedBox(height: 8),
                          TextField(
                            controller: _password,
                            enabled: !_loading,
                            obscureText: _hidePassword,
                            onSubmitted: (_) => _submit(),
                            decoration: InputDecoration(
                              hintText: 'Введите пароль',
                              prefixIcon: const Icon(
                                Icons.lock_outline_rounded,
                              ),
                              suffixIcon: IconButton(
                                tooltip: _hidePassword
                                    ? 'Показать пароль'
                                    : 'Скрыть пароль',
                                onPressed: () => setState(
                                  () => _hidePassword = !_hidePassword,
                                ),
                                icon: Icon(
                                  _hidePassword
                                      ? Icons.visibility_outlined
                                      : Icons.visibility_off_outlined,
                                ),
                              ),
                            ),
                          ),
                          if (_error != null) ...[
                            const SizedBox(height: 12),
                            Text(
                              _error!,
                              style: const TextStyle(
                                color: Color(0xFF555555),
                                fontSize: 13,
                              ),
                            ),
                          ],
                          const SizedBox(height: 25),
                          FilledButton(
                            onPressed: _loading ? null : _submit,
                            style: FilledButton.styleFrom(
                              minimumSize: const Size.fromHeight(50),
                              backgroundColor: _accent,
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(11),
                              ),
                            ),
                            child: _loading
                                ? const SizedBox(
                                    width: 22,
                                    height: 22,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                    ),
                                  )
                                : Text(
                                    _registerMode
                                        ? 'Зарегистрироваться'
                                        : 'Войти',
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                          ),
                          const SizedBox(height: 24),
                          TextButton(
                            onPressed: _loading
                                ? null
                                : () => setState(() {
                                    _registerMode = !_registerMode;
                                    _error = null;
                                  }),
                            child: Text(
                              _registerMode
                                  ? 'Уже есть аккаунт? Войти'
                                  : 'Нет аккаунта? Зарегистрироваться',
                            ),
                          ),
                          TextButton(
                            onPressed: _loading ? null : _checkConnection,
                            child: const Text(
                              'Проверить соединение с сервером',
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.profile});

  final UserProfile profile;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  String _section = 'home';
  String _settingsTab = 'Профиль';
  String _query = '';
  String _workspace = 'Личное';
  _Document? _openDocument;
  final TextEditingController _searchController = TextEditingController();

  final List<_Workspace> _workspaces = [
    _Workspace(
      'Личное',
      'Мои заметки и планы',
      Icons.person_outline_rounded,
      const Color(0xFFF0F0F0),
    ),
    _Workspace(
      'Учёба',
      'Проектная работа по ТППО',
      Icons.school_outlined,
      const Color(0xFFF0F0F0),
    ),
    _Workspace(
      'Идеи',
      'Черновики и вдохновение',
      Icons.lightbulb_outline_rounded,
      const Color(0xFFF0F0F0),
    ),
  ];

  final List<_Document> _documents = [
    _Document(
      title: 'План на неделю',
      excerpt:
          'Собрать задачи, распределить время и оставить место для отдыха.',
      workspace: 'Личное',
      updated: 'Сегодня, 10:42',
      icon: Icons.checklist_rounded,
      color: const Color(0xFFF1F1F1),
      favorite: true,
    ),
    _Document(
      title: 'Gocase — требования',
      excerpt: 'Функциональные требования, сценарии и критерии приёмки.',
      workspace: 'Учёба',
      updated: 'Вчера, 18:20',
      icon: Icons.description_outlined,
      color: const Color(0xFFF1F1F1),
      shared: true,
    ),
    _Document(
      title: 'Идеи для интерфейса',
      excerpt: 'Спокойная навигация, быстрый поиск и понятные настройки.',
      workspace: 'Идеи',
      updated: 'Вчера, 14:05',
      icon: Icons.auto_awesome_outlined,
      color: const Color(0xFFF1F1F1),
      favorite: true,
    ),
    _Document(
      title: 'Материалы к защите',
      excerpt: 'Собрать макеты, сценарии демонстрации и краткое описание.',
      workspace: 'Учёба',
      updated: '12 ноября',
      icon: Icons.folder_open_outlined,
      color: const Color(0xFFF1F1F1),
      shared: true,
    ),
    _Document(
      title: 'Старый список покупок',
      excerpt: 'Удалённая заметка',
      workspace: 'Личное',
      updated: '7 ноября',
      icon: Icons.delete_outline_rounded,
      color: const Color(0xFFF1F1F1),
      deleted: true,
    ),
  ];

  List<_Document> get _visibleDocuments {
    final q = _query.trim().toLowerCase();
    return _documents.where((document) {
      if (document.deleted) return _section == 'trash';
      if (_section == 'favorites' && !document.favorite) return false;
      if (_section == 'shared' && !document.shared) return false;
      if (_section == 'workspace' && document.workspace != _workspace) {
        return false;
      }
      if (q.isNotEmpty &&
          !document.title.toLowerCase().contains(q) &&
          !document.excerpt.toLowerCase().contains(q) &&
          !document.workspace.toLowerCase().contains(q)) {
        return false;
      }
      return true;
    }).toList();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  void _go(String section) {
    setState(() {
      _section = section;
      _openDocument = null;
      _query = '';
      _searchController.clear();
    });
  }

  void _open(_Document document) {
    setState(() {
      _openDocument = document;
      _section = 'page';
    });
  }

  Future<void> _newPage() async {
    final title = await _textDialog(
      title: 'Новая страница',
      label: 'Название страницы',
      action: 'Создать страницу',
    );
    if (title == null || title.trim().isEmpty) return;
    final page = _Document(
      title: title.trim(),
      excerpt: 'Новая страница — нажмите, чтобы добавить содержимое.',
      workspace: _workspace,
      updated: 'Только что',
      icon: Icons.article_outlined,
      color: const Color(0xFFF1F1F1),
    );
    setState(() {
      _documents.insert(0, page);
      _openDocument = page;
      _section = 'page';
    });
  }

  Future<void> _newWorkspace() async {
    final name = await _textDialog(
      title: 'Новое пространство',
      label: 'Название пространства',
      action: 'Создать пространство',
    );
    if (name == null || name.trim().isEmpty) return;
    setState(() {
      _workspaces.add(
        _Workspace(
          name.trim(),
          'Новое пространство',
          Icons.work_outline_rounded,
          const Color(0xFFF1F1F1),
        ),
      );
      _workspace = name.trim();
      _section = 'workspace';
      _openDocument = null;
    });
  }

  Future<String?> _textDialog({
    required String title,
    required String label,
    required String action,
  }) async {
    final controller = TextEditingController();
    final result = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: InputDecoration(labelText: label),
          onSubmitted: (_) => Navigator.pop(context, controller.text),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text),
            child: Text(action),
          ),
        ],
      ),
    );
    controller.dispose();
    return result;
  }

  String get _heading {
    if (_openDocument != null) return _openDocument!.title;
    switch (_section) {
      case 'search':
        return 'Поиск';
      case 'recent':
        return 'Недавние';
      case 'favorites':
        return 'Избранное';
      case 'shared':
        return 'Поделились со мной';
      case 'trash':
        return 'Корзина';
      case 'settings':
        return 'Настройки';
      case 'workspace':
        return _workspace;
      default:
        return 'Главная';
    }
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final compact = constraints.maxWidth < 880;
        final mobile = constraints.maxWidth < 650;
        final content = Column(
          children: [
            _TopBar(
              title: _heading,
              searchController: _searchController,
              onQueryChanged: (value) => setState(() {
                _query = value;
                if (value.trim().isNotEmpty) {
                  _section = 'search';
                  _openDocument = null;
                }
              }),
              onNewPage: _newPage,
              compact: compact,
              onSettings: () => _go('settings'),
            ),
            Expanded(child: _buildContent(mobile)),
          ],
        );

        if (compact) {
          return Scaffold(
            drawer: Drawer(
              backgroundColor: Colors.white,
              child: SafeArea(
                child: _Sidebar(
                  section: _section,
                  workspaces: _workspaces,
                  selectedWorkspace: _workspace,
                  onNavigate: (section) {
                    Navigator.pop(context);
                    _go(section);
                  },
                  onSelectWorkspace: (name) {
                    Navigator.pop(context);
                    setState(() {
                      _workspace = name;
                      _section = 'workspace';
                      _openDocument = null;
                    });
                  },
                  onNewWorkspace: () {
                    Navigator.pop(context);
                    _newWorkspace();
                  },
                  onLogout: _logout,
                ),
              ),
            ),
            appBar: AppBar(
              backgroundColor: Colors.white,
              surfaceTintColor: Colors.white,
              leading: Builder(
                builder: (context) => IconButton(
                  tooltip: 'Открыть меню',
                  icon: const Icon(Icons.menu_rounded),
                  onPressed: () => Scaffold.of(context).openDrawer(),
                ),
              ),
              title: Row(
                children: [
                  _BrandMark(size: 29),
                  const SizedBox(width: 9),
                  Text(
                    _heading,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: _ink,
                      fontWeight: FontWeight.w600,
                      fontSize: 16,
                    ),
                  ),
                ],
              ),
              actions: [
                IconButton(
                  tooltip: 'Новая страница',
                  onPressed: _newPage,
                  icon: const Icon(Icons.add_rounded),
                ),
              ],
            ),
            body: content,
          );
        }

        return Scaffold(
          body: Row(
            children: [
              SizedBox(
                width: 252,
                child: _Sidebar(
                  section: _section,
                  workspaces: _workspaces,
                  selectedWorkspace: _workspace,
                  onNavigate: _go,
                  onSelectWorkspace: (name) => setState(() {
                    _workspace = name;
                    _section = 'workspace';
                    _openDocument = null;
                  }),
                  onNewWorkspace: _newWorkspace,
                  onLogout: _logout,
                ),
              ),
              Expanded(child: content),
            ],
          ),
        );
      },
    );
  }

  Widget _buildContent(bool mobile) {
    if (_section == 'settings') {
      return _SettingsPage(
        selectedTab: _settingsTab,
        onSelectTab: (tab) => setState(() => _settingsTab = tab),
        workspaces: _workspaces,
        profile: widget.profile,
      );
    }
    if (_openDocument != null) {
      return _DocumentEditor(
        document: _openDocument!,
        onBack: () => setState(() {
          _openDocument = null;
          _section = 'workspace';
        }),
        onFavorite: () => setState(() {
          _openDocument!.favorite = !_openDocument!.favorite;
        }),
        onSave: (title, text) => setState(() {
          _openDocument!
            ..title = title
            ..excerpt = text
            ..updated = 'Только что';
        }),
      );
    }
    if (_section == 'home') {
      return _HomeOverview(
        documents: _documents.where((d) => !d.deleted).toList(),
        onOpen: _open,
        onNewPage: _newPage,
        onNavigate: _go,
        onFavorite: (document) => setState(() {
          document.favorite = !document.favorite;
        }),
      );
    }
    if (_section == 'search') {
      return _DocumentCollection(
        title: 'Ищите страницы и заметки',
        subtitle: 'Результаты появятся по названию или содержимому.',
        documents: _visibleDocuments,
        onOpen: _open,
        onFavorite: (document) => setState(() {
          document.favorite = !document.favorite;
        }),
        query: _query,
        emptyIcon: Icons.search_rounded,
      );
    }
    return _DocumentCollection(
      title: _section == 'workspace' ? 'Страницы пространства' : _heading,
      subtitle: _section == 'workspace'
          ? 'Материалы в пространстве «$_workspace»'
          : _section == 'trash'
          ? 'Недавно удалённые страницы и материалы'
          : 'Ваши материалы Gocase',
      documents: _visibleDocuments,
      onOpen: _open,
      onFavorite: (document) => setState(() {
        document.favorite = !document.favorite;
      }),
      query: _query,
      emptyIcon: _section == 'trash'
          ? Icons.delete_outline_rounded
          : Icons.description_outlined,
    );
  }

  bool _loggingOut = false;

  Future<void> _logout() async {
    if (_loggingOut) return;
    _loggingOut = true;
    final confirmed = await ApiService.instance.logout();
    if (!mounted) return;
    if (!confirmed) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Локальный выход выполнен, серверный отзыв не подтверждён',
          ),
        ),
      );
    }
    Navigator.of(context).pushAndRemoveUntil(
      MaterialPageRoute<void>(builder: (_) => const LoginPage()),
      (_) => false,
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({
    required this.section,
    required this.workspaces,
    required this.selectedWorkspace,
    required this.onNavigate,
    required this.onSelectWorkspace,
    required this.onNewWorkspace,
    required this.onLogout,
  });

  final String section;
  final List<_Workspace> workspaces;
  final String selectedWorkspace;
  final ValueChanged<String> onNavigate;
  final ValueChanged<String> onSelectWorkspace;
  final VoidCallback onNewWorkspace;
  final VoidCallback onLogout;

  @override
  Widget build(BuildContext context) {
    return Container(
      color: Colors.white,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 24, 18, 22),
            child: Row(
              children: [
                _BrandMark(size: 34),
                const SizedBox(width: 10),
                const Text(
                  'gocase',
                  style: TextStyle(
                    color: _ink,
                    fontSize: 20,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -.7,
                  ),
                ),
                const Spacer(),
                Icon(
                  Icons.keyboard_double_arrow_left_rounded,
                  size: 19,
                  color: _muted.withValues(alpha: .7),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: _NavTile(
              icon: Icons.home_outlined,
              label: 'Главная',
              active: section == 'home',
              onTap: () => onNavigate('home'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: _NavTile(
              icon: Icons.search_rounded,
              label: 'Поиск',
              shortcut: '⌘ K',
              active: section == 'search',
              onTap: () => onNavigate('search'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: _NavTile(
              icon: Icons.schedule_rounded,
              label: 'Недавние',
              active: section == 'recent',
              onTap: () => onNavigate('recent'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: _NavTile(
              icon: Icons.star_border_rounded,
              label: 'Избранное',
              active: section == 'favorites',
              onTap: () => onNavigate('favorites'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: _NavTile(
              icon: Icons.people_outline_rounded,
              label: 'Поделились со мной',
              active: section == 'shared',
              onTap: () => onNavigate('shared'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
            child: _NavTile(
              icon: Icons.delete_outline_rounded,
              label: 'Корзина',
              active: section == 'trash',
              onTap: () => onNavigate('trash'),
            ),
          ),
          const Padding(
            padding: EdgeInsets.symmetric(horizontal: 20),
            child: Divider(height: 18, color: _line),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(21, 5, 15, 8),
            child: Row(
              children: [
                const Expanded(
                  child: Text(
                    'РАБОЧИЕ ПРОСТРАНСТВА',
                    style: TextStyle(
                      color: _muted,
                      fontSize: 9.5,
                      fontWeight: FontWeight.w700,
                      letterSpacing: .8,
                    ),
                  ),
                ),
                InkWell(
                  borderRadius: BorderRadius.circular(7),
                  onTap: onNewWorkspace,
                  child: const Padding(
                    padding: EdgeInsets.all(4),
                    child: Icon(Icons.add_rounded, size: 18, color: _muted),
                  ),
                ),
              ],
            ),
          ),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              children: [
                for (final workspace in workspaces) ...[
                  _WorkspaceTile(
                    workspace: workspace,
                    active:
                        selectedWorkspace == workspace.name &&
                        section == 'workspace',
                    onTap: () => onSelectWorkspace(workspace.name),
                  ),
                  if (selectedWorkspace == workspace.name)
                    Padding(
                      padding: const EdgeInsets.only(
                        left: 34,
                        top: 2,
                        bottom: 7,
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (final label in _sidebarPageNames(workspace.name))
                            InkWell(
                              onTap: () => onSelectWorkspace(workspace.name),
                              borderRadius: BorderRadius.circular(7),
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 7,
                                  horizontal: 8,
                                ),
                                child: Text(
                                  label,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    color: _muted,
                                    fontSize: 12,
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                ],
              ],
            ),
          ),
          const Divider(height: 1, color: _line),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
            child: Column(
              children: [
                _NavTile(
                  icon: Icons.settings_outlined,
                  label: 'Настройки',
                  active: section == 'settings',
                  onTap: () => onNavigate('settings'),
                ),
                const SizedBox(height: 9),
                InkWell(
                  borderRadius: BorderRadius.circular(12),
                  onTap: () => _showProfileMenu(context, onLogout),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 8,
                    ),
                    child: Row(
                      children: [
                        _Avatar(
                          initials:
                              ApiService.instance.currentUser?.initials ?? '?',
                          size: 34,
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                ApiService.instance.currentUser?.displayName ??
                                    'Пользователь',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: _ink,
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              const SizedBox(height: 3),
                              Text(
                                ApiService.instance.currentUser?.email ?? '',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: _muted,
                                  fontSize: 10.5,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const Icon(
                          Icons.more_horiz_rounded,
                          color: _muted,
                          size: 19,
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  List<String> _sidebarPageNames(String name) {
    switch (name) {
      case 'Учёба':
        return const ['Gocase — требования', 'Материалы к защите'];
      case 'Идеи':
        return const ['Идеи для интерфейса'];
      default:
        return const ['План на неделю'];
    }
  }

  void _showProfileMenu(BuildContext context, VoidCallback onLogout) {
    showModalBottomSheet<void>(
      context: context,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.account_circle_outlined),
              title: const Text('Профиль и настройки'),
              onTap: () => Navigator.pop(context),
            ),
            ListTile(
              leading: const Icon(Icons.logout_rounded),
              title: const Text('Выйти из аккаунта'),
              onTap: () {
                Navigator.pop(context);
                onLogout();
              },
            ),
          ],
        ),
      ),
    );
  }
}

class _TopBar extends StatelessWidget {
  const _TopBar({
    required this.title,
    required this.searchController,
    required this.onQueryChanged,
    required this.onNewPage,
    required this.compact,
    required this.onSettings,
  });

  final String title;
  final TextEditingController searchController;
  final ValueChanged<String> onQueryChanged;
  final VoidCallback onNewPage;
  final bool compact;
  final VoidCallback onSettings;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 72,
      padding: EdgeInsets.symmetric(horizontal: compact ? 18 : 32),
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(bottom: BorderSide(color: _line)),
      ),
      child: Row(
        children: [
          if (!compact)
            Expanded(
              child: Row(
                children: [
                  const Text(
                    'Мои материалы',
                    style: TextStyle(color: _muted, fontSize: 12),
                  ),
                  const Padding(
                    padding: EdgeInsets.symmetric(horizontal: 10),
                    child: Icon(
                      Icons.chevron_right_rounded,
                      color: _muted,
                      size: 16,
                    ),
                  ),
                  Flexible(
                    child: Text(
                      title,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ],
              ),
            )
          else
            const Spacer(),
          SizedBox(
            width: compact ? 190 : 260,
            height: 38,
            child: TextField(
              controller: searchController,
              onChanged: onQueryChanged,
              decoration: const InputDecoration(
                hintText: 'Поиск по Gocase',
                prefixIcon: Icon(Icons.search_rounded, size: 18),
                contentPadding: EdgeInsets.symmetric(vertical: 0),
                isDense: true,
              ),
            ),
          ),
          const SizedBox(width: 12),
          if (!compact)
            FilledButton.icon(
              onPressed: onNewPage,
              icon: const Icon(Icons.add_rounded, size: 18),
              label: const Text('Новая страница'),
              style: FilledButton.styleFrom(
                backgroundColor: _accent,
                foregroundColor: Colors.white,
                minimumSize: const Size(160, 38),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(10),
                ),
              ),
            )
          else
            IconButton(
              tooltip: 'Настройки',
              onPressed: onSettings,
              icon: const Icon(Icons.settings_outlined, color: _muted),
            ),
          const SizedBox(width: 10),
          if (!compact)
            _Avatar(
              initials: ApiService.instance.currentUser?.initials ?? '?',
              size: 34,
            )
          else
            const Icon(
              Icons.notifications_none_rounded,
              color: _muted,
              size: 21,
            ),
        ],
      ),
    );
  }
}

class _HomeOverview extends StatelessWidget {
  const _HomeOverview({
    required this.documents,
    required this.onOpen,
    required this.onNewPage,
    required this.onNavigate,
    required this.onFavorite,
  });

  final List<_Document> documents;
  final ValueChanged<_Document> onOpen;
  final VoidCallback onNewPage;
  final ValueChanged<String> onNavigate;
  final ValueChanged<_Document> onFavorite;

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final mobile = width < 650;
    final recent = documents.where((d) => !d.deleted).take(4).toList();
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(mobile ? 18 : 38, 28, mobile ? 18 : 38, 44),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1180),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Главная',
                          style: TextStyle(
                            color: _muted,
                            fontSize: 12,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                        const SizedBox(height: 9),
                        Text(
                          'Привет, ${ApiService.instance.currentUser?.displayName ?? 'пользователь'} 👋',
                          style: const TextStyle(
                            color: _ink,
                            fontSize: 29,
                            fontWeight: FontWeight.w700,
                            letterSpacing: -.9,
                          ),
                        ),
                        const SizedBox(height: 7),
                        const Text(
                          'Продолжим с того места, где остановились?',
                          style: TextStyle(color: _muted, fontSize: 14),
                        ),
                      ],
                    ),
                  ),
                  if (!mobile)
                    OutlinedButton.icon(
                      onPressed: onNewPage,
                      icon: const Icon(Icons.add_rounded, size: 18),
                      label: const Text('Создать страницу'),
                      style: OutlinedButton.styleFrom(
                        foregroundColor: _ink,
                        side: const BorderSide(color: _line),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 15,
                          vertical: 14,
                        ),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 28),
              _WelcomeCard(onNewPage: onNewPage),
              const SizedBox(height: 27),
              Row(
                children: [
                  const Expanded(child: _SectionHeading('Быстрый доступ')),
                  TextButton.icon(
                    onPressed: () => onNavigate('favorites'),
                    icon: const Icon(Icons.arrow_forward_rounded, size: 15),
                    label: const Text('Все избранное'),
                    style: TextButton.styleFrom(foregroundColor: _accent),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              LayoutBuilder(
                builder: (context, constraints) {
                  final count = constraints.maxWidth > 850
                      ? 4
                      : constraints.maxWidth > 540
                      ? 2
                      : 1;
                  final favorites = documents.where((d) => d.favorite).toList();
                  if (favorites.isEmpty) {
                    return _EmptyPanel(
                      icon: Icons.star_outline_rounded,
                      title: 'Пока нет избранных страниц',
                      subtitle: 'Отметьте звёздочкой нужные материалы.',
                    );
                  }
                  return GridView.builder(
                    itemCount: favorites.length < 4 ? favorites.length : 4,
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                      crossAxisCount: count,
                      crossAxisSpacing: 13,
                      mainAxisSpacing: 13,
                      mainAxisExtent: 158,
                    ),
                    itemBuilder: (context, index) => _QuickCard(
                      document: favorites[index],
                      onTap: () => onOpen(favorites[index]),
                    ),
                  );
                },
              ),
              const SizedBox(height: 28),
              Row(
                children: [
                  const Expanded(child: _SectionHeading('Недавно открывали')),
                  TextButton.icon(
                    onPressed: () => onNavigate('recent'),
                    icon: const Icon(Icons.arrow_forward_rounded, size: 15),
                    label: const Text('Все недавние'),
                    style: TextButton.styleFrom(foregroundColor: _accent),
                  ),
                ],
              ),
              const SizedBox(height: 9),
              _RecentList(
                documents: recent,
                onOpen: onOpen,
                onFavorite: onFavorite,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _WelcomeCard extends StatelessWidget {
  const _WelcomeCard({required this.onNewPage});

  final VoidCallback onNewPage;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [Color(0xFF262626), Color(0xFF484848)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(18),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: .14),
            blurRadius: 24,
            offset: const Offset(0, 10),
          ),
        ],
      ),
      child: Stack(
        children: [
          Positioned(
            right: 10,
            top: -25,
            child: Icon(
              Icons.grid_view_rounded,
              size: 150,
              color: Colors.white.withValues(alpha: .1),
            ),
          ),
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 520),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 6,
                  ),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: .16),
                    borderRadius: BorderRadius.circular(30),
                  ),
                  child: const Text(
                    'ВАШЕ ПРОСТРАНСТВО',
                    style: TextStyle(
                      color: Colors.white,
                      letterSpacing: .8,
                      fontSize: 9,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(height: 15),
                const Text(
                  'Идеи обретают порядок',
                  style: TextStyle(
                    color: Colors.white,
                    fontSize: 23,
                    fontWeight: FontWeight.w700,
                    letterSpacing: -.4,
                  ),
                ),
                const SizedBox(height: 7),
                Text(
                  'Создавайте страницы, собирайте заметки и держите проекты под рукой.',
                  style: TextStyle(
                    color: Colors.white.withValues(alpha: .84),
                    fontSize: 13,
                    height: 1.5,
                  ),
                ),
                const SizedBox(height: 18),
                FilledButton.tonalIcon(
                  onPressed: onNewPage,
                  icon: const Icon(Icons.add_rounded, size: 17),
                  label: const Text('Новая страница'),
                  style: FilledButton.styleFrom(
                    backgroundColor: Colors.white,
                    foregroundColor: _accent,
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 11,
                    ),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(9),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _DocumentCollection extends StatelessWidget {
  const _DocumentCollection({
    required this.title,
    required this.subtitle,
    required this.documents,
    required this.onOpen,
    required this.onFavorite,
    required this.query,
    required this.emptyIcon,
  });

  final String title;
  final String subtitle;
  final List<_Document> documents;
  final ValueChanged<_Document> onOpen;
  final ValueChanged<_Document> onFavorite;
  final String query;
  final IconData emptyIcon;

  @override
  Widget build(BuildContext context) {
    final mobile = MediaQuery.sizeOf(context).width < 650;
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(mobile ? 18 : 38, 28, mobile ? 18 : 38, 42),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1180),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 7),
              Text(
                query.isEmpty ? subtitle : 'Результаты для «$query»',
                style: const TextStyle(color: _muted, fontSize: 13),
              ),
              const SizedBox(height: 23),
              if (documents.isEmpty)
                _EmptyPanel(
                  icon: emptyIcon,
                  title: query.isEmpty
                      ? 'Здесь пока пусто'
                      : 'Ничего не найдено',
                  subtitle: query.isEmpty
                      ? 'Создайте страницу или выберите другой раздел.'
                      : 'Попробуйте изменить поисковый запрос.',
                )
              else
                _RecentList(
                  documents: documents,
                  onOpen: onOpen,
                  onFavorite: onFavorite,
                  showWorkspace: true,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _RecentList extends StatelessWidget {
  const _RecentList({
    required this.documents,
    required this.onOpen,
    required this.onFavorite,
    this.showWorkspace = false,
  });

  final List<_Document> documents;
  final ValueChanged<_Document> onOpen;
  final ValueChanged<_Document> onFavorite;
  final bool showWorkspace;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(15),
        border: Border.all(color: _line),
      ),
      child: Column(
        children: [
          for (var i = 0; i < documents.length; i++) ...[
            _DocumentRow(
              document: documents[i],
              showWorkspace: showWorkspace,
              onTap: () => onOpen(documents[i]),
              onFavorite: () => onFavorite(documents[i]),
            ),
            if (i != documents.length - 1)
              const Divider(height: 1, indent: 60, endIndent: 15, color: _line),
          ],
        ],
      ),
    );
  }
}

class _DocumentRow extends StatelessWidget {
  const _DocumentRow({
    required this.document,
    required this.showWorkspace,
    required this.onTap,
    required this.onFavorite,
  });

  final _Document document;
  final bool showWorkspace;
  final VoidCallback onTap;
  final VoidCallback onFavorite;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(13),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 12),
        child: Row(
          children: [
            _DocumentIcon(document: document, size: 36),
            const SizedBox(width: 13),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    document.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: _ink,
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    document.excerpt,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: _muted, fontSize: 11.5),
                  ),
                ],
              ),
            ),
            if (showWorkspace && MediaQuery.sizeOf(context).width > 700) ...[
              const SizedBox(width: 15),
              _Pill(label: document.workspace, color: const Color(0xFFF1F1F1)),
            ],
            if (MediaQuery.sizeOf(context).width > 700) ...[
              const SizedBox(width: 18),
              SizedBox(
                width: 92,
                child: Text(
                  document.updated,
                  textAlign: TextAlign.right,
                  style: const TextStyle(color: _muted, fontSize: 10.5),
                ),
              ),
            ],
            const SizedBox(width: 9),
            IconButton(
              tooltip: document.favorite
                  ? 'Убрать из избранного'
                  : 'Добавить в избранное',
              onPressed: onFavorite,
              visualDensity: VisualDensity.compact,
              icon: Icon(
                document.favorite
                    ? Icons.star_rounded
                    : Icons.star_border_rounded,
                size: 19,
                color: document.favorite ? _accent : _muted,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _QuickCard extends StatelessWidget {
  const _QuickCard({required this.document, required this.onTap});

  final _Document document;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(15),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(15),
        child: Container(
          padding: const EdgeInsets.all(15),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(15),
            border: Border.all(color: _line),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  _DocumentIcon(document: document, size: 32),
                  const Spacer(),
                  const Icon(Icons.star_rounded, size: 18, color: _accent),
                ],
              ),
              const Spacer(),
              Text(
                document.title,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: _ink,
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 5),
              Text(
                document.workspace,
                style: const TextStyle(color: _muted, fontSize: 11),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _DocumentEditor extends StatefulWidget {
  const _DocumentEditor({
    required this.document,
    required this.onBack,
    required this.onFavorite,
    required this.onSave,
  });

  final _Document document;
  final VoidCallback onBack;
  final VoidCallback onFavorite;
  final void Function(String title, String text) onSave;

  @override
  State<_DocumentEditor> createState() => _DocumentEditorState();
}

class _DocumentEditorState extends State<_DocumentEditor> {
  late final TextEditingController _title;
  late final TextEditingController _body;

  @override
  void initState() {
    super.initState();
    _title = TextEditingController(text: widget.document.title);
    _body = TextEditingController(text: widget.document.excerpt);
  }

  @override
  void dispose() {
    _title.dispose();
    _body.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final mobile = MediaQuery.sizeOf(context).width < 650;
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(mobile ? 18 : 42, 25, mobile ? 18 : 42, 70),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 850),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  TextButton.icon(
                    onPressed: widget.onBack,
                    icon: const Icon(Icons.arrow_back_rounded, size: 17),
                    label: const Text('Назад'),
                    style: TextButton.styleFrom(foregroundColor: _muted),
                  ),
                  const Spacer(),
                  IconButton(
                    tooltip: widget.document.favorite
                        ? 'Убрать из избранного'
                        : 'В избранное',
                    onPressed: widget.onFavorite,
                    icon: Icon(
                      widget.document.favorite
                          ? Icons.star_rounded
                          : Icons.star_border_rounded,
                      color: widget.document.favorite ? _accent : _muted,
                    ),
                  ),
                  const SizedBox(width: 5),
                  FilledButton.icon(
                    onPressed: () {
                      widget.onSave(_title.text.trim(), _body.text.trim());
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('Изменения сохранены')),
                      );
                    },
                    icon: const Icon(Icons.check_rounded, size: 17),
                    label: const Text('Сохранить'),
                    style: FilledButton.styleFrom(backgroundColor: _accent),
                  ),
                ],
              ),
              const SizedBox(height: 32),
              Row(
                children: [
                  _DocumentIcon(document: widget.document, size: 43),
                  const SizedBox(width: 13),
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        widget.document.workspace,
                        style: const TextStyle(color: _muted, fontSize: 11),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        'Изменено ${widget.document.updated}',
                        style: const TextStyle(color: _muted, fontSize: 10),
                      ),
                    ],
                  ),
                ],
              ),
              const SizedBox(height: 16),
              TextField(
                controller: _title,
                maxLines: null,
                style: const TextStyle(
                  color: _ink,
                  fontSize: 34,
                  height: 1.2,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -1,
                ),
                decoration: const InputDecoration(
                  hintText: 'Название страницы',
                  border: InputBorder.none,
                  filled: false,
                  contentPadding: EdgeInsets.zero,
                ),
              ),
              const SizedBox(height: 18),
              Container(
                padding: const EdgeInsets.all(20),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(15),
                  border: Border.all(color: _line),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Text(
                      'Содержимое страницы',
                      style: TextStyle(
                        color: _muted,
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _body,
                      minLines: 8,
                      maxLines: null,
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 14,
                        height: 1.7,
                      ),
                      decoration: const InputDecoration(
                        hintText: 'Начните вводить текст…',
                        border: InputBorder.none,
                        filled: false,
                        contentPadding: EdgeInsets.zero,
                      ),
                    ),
                    const Divider(color: _line),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        _EditorTool(
                          icon: Icons.title_rounded,
                          label: 'Заголовок',
                          onTap: () => _insertText('# Заголовок'),
                        ),
                        _EditorTool(
                          icon: Icons.format_list_bulleted_rounded,
                          label: 'Список',
                          onTap: () => _insertText('• Новый пункт'),
                        ),
                        _EditorTool(
                          icon: Icons.table_chart_outlined,
                          label: 'Таблица',
                          onTap: () => _insertText('Таблица'),
                        ),
                        _EditorTool(
                          icon: Icons.attach_file_rounded,
                          label: 'Файл',
                          onTap: () => _insertText('Вложение'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
              const Text(
                'Все изменения сохраняются в этом демо-сеансе.',
                style: TextStyle(color: _muted, fontSize: 11),
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _insertText(String value) {
    final current = _body.text;
    _body.text = current.isEmpty ? value : '$current\n\n$value';
    _body.selection = TextSelection.collapsed(offset: _body.text.length);
    setState(() {});
  }
}

class _SettingsPage extends StatelessWidget {
  const _SettingsPage({
    required this.selectedTab,
    required this.onSelectTab,
    required this.workspaces,
    required this.profile,
  });

  final String selectedTab;
  final ValueChanged<String> onSelectTab;
  final List<_Workspace> workspaces;
  final UserProfile profile;

  static const _tabs = [
    ('Профиль', Icons.person_outline_rounded),
    ('Безопасность', Icons.shield_outlined),
    ('Уведомления', Icons.notifications_none_rounded),
    ('Пространства', Icons.work_outline_rounded),
    ('Участники', Icons.people_outline_rounded),
  ];

  @override
  Widget build(BuildContext context) {
    final mobile = MediaQuery.sizeOf(context).width < 760;
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(mobile ? 18 : 38, 25, mobile ? 18 : 38, 42),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1080),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Управляйте аккаунтом и рабочей средой',
                style: TextStyle(color: _muted, fontSize: 13),
              ),
              const SizedBox(height: 20),
              if (mobile)
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      for (final tab in _tabs)
                        Padding(
                          padding: const EdgeInsets.only(right: 7),
                          child: ChoiceChip(
                            label: Text(tab.$1),
                            selected: selectedTab == tab.$1,
                            onSelected: (_) => onSelectTab(tab.$1),
                          ),
                        ),
                    ],
                  ),
                )
              else
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SizedBox(
                      width: 205,
                      child: Column(
                        children: [
                          for (final tab in _tabs)
                            _SettingsNavTile(
                              icon: tab.$2,
                              label: tab.$1,
                              active: selectedTab == tab.$1,
                              onTap: () => onSelectTab(tab.$1),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 26),
                    Expanded(
                      child: _settingsContent(context, workspaces, profile),
                    ),
                  ],
                ),
              if (mobile) ...[
                const SizedBox(height: 16),
                _settingsContent(context, workspaces, profile),
              ],
            ],
          ),
        ),
      ),
    );
  }

  Widget _settingsContent(
    BuildContext context,
    List<_Workspace> spaces,
    UserProfile profile,
  ) {
    switch (selectedTab) {
      case 'Безопасность':
        return _SettingsCard(
          title: 'Безопасность аккаунта',
          subtitle: 'Настройки входа и защиты профиля.',
          child: Column(
            children: [
              const _SettingRow(
                icon: Icons.lock_outline_rounded,
                title: 'Пароль',
                subtitle: 'Последнее изменение — давно',
                action: 'Изменить',
              ),
              const Divider(color: _line),
              const _SettingRow(
                icon: Icons.devices_outlined,
                title: 'Активные сессии',
                subtitle: 'Сейчас выполнен вход на этом устройстве',
                action: 'Просмотреть',
              ),
              const Divider(color: _line),
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                value: false,
                onChanged: (_) => _showDemoNotice(context),
                title: const Text(
                  'Двухэтапная проверка',
                  style: TextStyle(
                    color: _ink,
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                subtitle: const Text(
                  'Дополнительная защита при входе',
                  style: TextStyle(color: _muted, fontSize: 11),
                ),
              ),
            ],
          ),
        );
      case 'Уведомления':
        return _SettingsCard(
          title: 'Уведомления',
          subtitle: 'Выберите, о чём Gocase будет сообщать.',
          child: Column(
            children: [
              _ToggleRow(title: 'Упоминания и комментарии', initial: true),
              const Divider(color: _line),
              _ToggleRow(title: 'Изменения в общих страницах', initial: true),
              const Divider(color: _line),
              _ToggleRow(title: 'Новости и советы Gocase', initial: false),
            ],
          ),
        );
      case 'Пространства':
        return _SettingsCard(
          title: 'Рабочие пространства',
          subtitle: 'Личные и командные области с вашими страницами.',
          child: Column(
            children: [
              for (var i = 0; i < spaces.length; i++) ...[
                _WorkspaceSettingRow(workspace: spaces[i]),
                if (i < spaces.length - 1) const Divider(color: _line),
              ],
              const Divider(color: _line),
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  onPressed: () => _showDemoNotice(context),
                  icon: const Icon(Icons.add_rounded, size: 17),
                  label: const Text('Создать пространство'),
                ),
              ),
            ],
          ),
        );
      case 'Участники':
        return _SettingsCard(
          title: 'Участники пространства',
          subtitle: 'Управляйте доступом и ролями пользователей.',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Align(
                alignment: Alignment.centerRight,
                child: FilledButton.icon(
                  onPressed: () => _inviteDialog(context),
                  icon: const Icon(Icons.person_add_alt_1_rounded, size: 17),
                  label: const Text('Пригласить'),
                  style: FilledButton.styleFrom(backgroundColor: _accent),
                ),
              ),
              const SizedBox(height: 8),
              const _MemberRow(
                initials: 'АК',
                name: 'Алексей К.',
                email: 'alexey@example.com',
                role: 'Владелец',
              ),
              const Divider(color: _line),
              const _MemberRow(
                initials: 'МК',
                name: 'Мария К.',
                email: 'maria@example.com',
                role: 'Редактор',
              ),
              const Divider(color: _line),
              const _MemberRow(
                initials: 'ИС',
                name: 'Илья С.',
                email: 'ilya@example.com',
                role: 'Читатель',
              ),
            ],
          ),
        );
      default:
        return _profileSettings(profile);
    }
  }

  Widget _profileSettings(UserProfile profile) {
    final displayName = profile.fullName?.trim().isNotEmpty == true
        ? profile.fullName!.trim()
        : profile.email.split('@').first;
    final initials = displayName
        .split(RegExp(r'\s+'))
        .where((part) => part.isNotEmpty)
        .take(2)
        .map((part) => part.substring(0, 1).toUpperCase())
        .join();
    return _SettingsCard(
      title: 'Личные данные',
      subtitle: 'Информация, которая отображается в вашем аккаунте.',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Center(
            child: Column(
              children: [
                _Avatar(initials: initials.isEmpty ? 'G' : initials, size: 66),
                SizedBox(height: 9),
                Text(
                  displayName,
                  style: TextStyle(
                    color: _accent,
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 23),
          const _FieldLabel('Имя'),
          const SizedBox(height: 7),
          _ProfileValue(value: profile.fullName ?? 'Не указано'),
          const SizedBox(height: 15),
          const _FieldLabel('Электронная почта'),
          const SizedBox(height: 7),
          _ProfileValue(value: profile.email),
          const SizedBox(height: 10),
          const Text(
            'Данные загружены из аккаунта на сервере.',
            style: TextStyle(color: _muted, fontSize: 12),
          ),
        ],
      ),
    );
  }

  void _showDemoNotice(BuildContext context) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Настройка доступна в демо-макете')),
    );
  }

  Future<void> _inviteDialog(BuildContext context) async {
    final controller = TextEditingController();
    final email = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Пригласить участника'),
        content: TextField(
          controller: controller,
          decoration: const InputDecoration(
            labelText: 'Логин или электронная почта',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text),
            child: const Text('Продолжить'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (email != null && email.trim().isNotEmpty && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Приглашение для $email подготовлено')),
      );
    }
  }
}

class _WorkspaceSettingRow extends StatelessWidget {
  const _WorkspaceSettingRow({required this.workspace});

  final _Workspace workspace;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: Row(
        children: [
          Container(
            width: 38,
            height: 38,
            decoration: BoxDecoration(
              color: workspace.color,
              borderRadius: BorderRadius.circular(11),
            ),
            child: Icon(workspace.icon, color: _accent, size: 19),
          ),
          const SizedBox(width: 11),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  workspace.name,
                  style: const TextStyle(
                    color: _ink,
                    fontWeight: FontWeight.w600,
                    fontSize: 12,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  workspace.description,
                  style: const TextStyle(color: _muted, fontSize: 11),
                ),
              ],
            ),
          ),
          const _Pill(label: 'Владелец', color: Color(0xFFF1F1F1)),
          IconButton(
            onPressed: () => ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text('Настройки пространства доступны в демо'),
              ),
            ),
            icon: const Icon(Icons.more_horiz_rounded, color: _muted),
          ),
        ],
      ),
    );
  }
}

class _MemberRow extends StatelessWidget {
  const _MemberRow({
    required this.initials,
    required this.name,
    required this.email,
    required this.role,
  });

  final String initials;
  final String name;
  final String email;
  final String role;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 11),
      child: Row(
        children: [
          _Avatar(initials: initials, size: 36),
          const SizedBox(width: 11),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  name,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  email,
                  style: const TextStyle(color: _muted, fontSize: 10.5),
                ),
              ],
            ),
          ),
          DropdownButton<String>(
            value: role,
            underline: const SizedBox.shrink(),
            items: const [
              DropdownMenuItem(value: 'Владелец', child: Text('Владелец')),
              DropdownMenuItem(value: 'Редактор', child: Text('Редактор')),
              DropdownMenuItem(value: 'Читатель', child: Text('Читатель')),
            ],
            onChanged: (_) => ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(content: Text('Изменение роли доступно в демо')),
            ),
          ),
        ],
      ),
    );
  }
}

class _ToggleRow extends StatefulWidget {
  const _ToggleRow({required this.title, required this.initial});

  final String title;
  final bool initial;

  @override
  State<_ToggleRow> createState() => _ToggleRowState();
}

class _ToggleRowState extends State<_ToggleRow> {
  late bool _value = widget.initial;

  @override
  Widget build(BuildContext context) {
    return SwitchListTile.adaptive(
      contentPadding: EdgeInsets.zero,
      value: _value,
      onChanged: (value) => setState(() => _value = value),
      title: Text(
        widget.title,
        style: const TextStyle(
          color: _ink,
          fontSize: 13,
          fontWeight: FontWeight.w600,
        ),
      ),
      subtitle: const Text(
        'Уведомления в приложении',
        style: TextStyle(color: _muted, fontSize: 11),
      ),
    );
  }
}

class _SettingsCard extends StatelessWidget {
  const _SettingsCard({
    required this.title,
    required this.subtitle,
    required this.child,
  });

  final String title;
  final String subtitle;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(22),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: _line),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(
              color: _ink,
              fontSize: 17,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 5),
          Text(subtitle, style: const TextStyle(color: _muted, fontSize: 12)),
          const SizedBox(height: 20),
          child,
        ],
      ),
    );
  }
}

class _SettingsNavTile extends StatelessWidget {
  const _SettingsNavTile({
    required this.icon,
    required this.label,
    required this.active,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 5),
      child: ListTile(
        dense: true,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        selected: active,
        selectedTileColor: const Color(0xFFF0F0F0),
        leading: Icon(icon, size: 18, color: active ? _accent : _muted),
        title: Text(
          label,
          style: TextStyle(
            color: active ? _accent : _ink,
            fontSize: 12,
            fontWeight: active ? FontWeight.w600 : FontWeight.w500,
          ),
        ),
        onTap: onTap,
      ),
    );
  }
}

class _SettingRow extends StatelessWidget {
  const _SettingRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.action,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final String action;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: Row(
        children: [
          Icon(icon, color: _muted, size: 19),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  subtitle,
                  style: const TextStyle(color: _muted, fontSize: 11),
                ),
              ],
            ),
          ),
          TextButton(
            onPressed: () => ScaffoldMessenger.of(
              context,
            ).showSnackBar(SnackBar(content: Text('$action — демо-настройка'))),
            child: Text(action),
          ),
        ],
      ),
    );
  }
}

class _WorkspaceTile extends StatelessWidget {
  const _WorkspaceTile({
    required this.workspace,
    required this.active,
    required this.onTap,
  });

  final _Workspace workspace;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 2),
      child: Material(
        color: active ? const Color(0xFFF0F0F0) : Colors.transparent,
        borderRadius: BorderRadius.circular(9),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(9),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 9),
            child: Row(
              children: [
                Container(
                  width: 23,
                  height: 23,
                  decoration: BoxDecoration(
                    color: workspace.color,
                    borderRadius: BorderRadius.circular(7),
                  ),
                  child: Icon(
                    workspace.icon,
                    size: 14,
                    color: const Color(0xFF333333),
                  ),
                ),
                const SizedBox(width: 9),
                Expanded(
                  child: Text(
                    workspace.name,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: active ? _accent : _ink,
                      fontSize: 12,
                      fontWeight: active ? FontWeight.w600 : FontWeight.w500,
                    ),
                  ),
                ),
                Icon(
                  Icons.keyboard_arrow_down_rounded,
                  size: 17,
                  color: active ? _accent : _muted,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _NavTile extends StatelessWidget {
  const _NavTile({
    required this.icon,
    required this.label,
    required this.active,
    required this.onTap,
    this.shortcut,
  });

  final IconData icon;
  final String label;
  final bool active;
  final VoidCallback onTap;
  final String? shortcut;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 3),
      child: Material(
        color: active ? const Color(0xFFF0F0F0) : Colors.transparent,
        borderRadius: BorderRadius.circular(9),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(9),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
            child: Row(
              children: [
                Icon(icon, size: 18, color: active ? _accent : _muted),
                const SizedBox(width: 11),
                Expanded(
                  child: Text(
                    label,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: active ? _accent : _ink,
                      fontSize: 12,
                      fontWeight: active ? FontWeight.w600 : FontWeight.w500,
                    ),
                  ),
                ),
                if (shortcut != null)
                  Text(
                    shortcut!,
                    style: const TextStyle(color: _muted, fontSize: 9),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _BrandMark extends StatelessWidget {
  const _BrandMark({required this.size});

  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: _accent,
        borderRadius: BorderRadius.circular(size * .29),
      ),
      child: Icon(Icons.widgets_rounded, color: Colors.white, size: size * .57),
    );
  }
}

class _Avatar extends StatelessWidget {
  const _Avatar({required this.initials, required this.size});

  final String initials;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: const Color(0xFFE8E8E8),
        borderRadius: BorderRadius.circular(size / 2),
      ),
      child: Text(
        initials,
        style: TextStyle(
          color: _accent,
          fontSize: size * .31,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

class _DocumentIcon extends StatelessWidget {
  const _DocumentIcon({required this.document, required this.size});

  final _Document document;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: document.color,
        borderRadius: BorderRadius.circular(10),
      ),
      child: Icon(document.icon, size: size * .52, color: _accent),
    );
  }
}

class _Pill extends StatelessWidget {
  const _Pill({required this.label, required this.color});

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Text(
        label,
        style: const TextStyle(
          color: Color(0xFF454545),
          fontSize: 10,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}

class _EmptyPanel extends StatelessWidget {
  const _EmptyPanel({
    required this.icon,
    required this.title,
    required this.subtitle,
  });

  final IconData icon;
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 42),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(15),
        border: Border.all(color: _line),
      ),
      child: Column(
        children: [
          Icon(icon, color: _accent, size: 34),
          const SizedBox(height: 11),
          Text(
            title,
            style: const TextStyle(
              color: _ink,
              fontWeight: FontWeight.w600,
              fontSize: 14,
            ),
          ),
          const SizedBox(height: 5),
          Text(
            subtitle,
            textAlign: TextAlign.center,
            style: const TextStyle(color: _muted, fontSize: 12),
          ),
        ],
      ),
    );
  }
}

class _SectionHeading extends StatelessWidget {
  const _SectionHeading(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      style: const TextStyle(
        color: _ink,
        fontSize: 16,
        fontWeight: FontWeight.w700,
        letterSpacing: -.2,
      ),
    );
  }
}

class _ProfileValue extends StatelessWidget {
  const _ProfileValue({required this.value});

  final String value;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
    decoration: BoxDecoration(
      color: const Color(0xFFF4F4F4),
      border: Border.all(color: _line),
      borderRadius: BorderRadius.circular(11),
    ),
    child: Text(value, style: const TextStyle(color: _ink, fontSize: 13)),
  );
}

class _FieldLabel extends StatelessWidget {
  const _FieldLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      style: const TextStyle(
        color: _ink,
        fontSize: 12,
        fontWeight: FontWeight.w600,
      ),
    );
  }
}

class _EditorTool extends StatelessWidget {
  const _EditorTool({
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return ActionChip(
      onPressed: onTap,
      avatar: Icon(icon, size: 16, color: _accent),
      label: Text(label, style: const TextStyle(fontSize: 11)),
      backgroundColor: const Color(0xFFF1F1F1),
      side: BorderSide.none,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
    );
  }
}

class _GlowOrb extends StatelessWidget {
  const _GlowOrb({required this.size, required this.color});

  final double size;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: RadialGradient(
          colors: [color.withValues(alpha: .34), color.withValues(alpha: 0)],
        ),
      ),
    );
  }
}

class _Workspace {
  _Workspace(this.name, this.description, this.icon, this.color);

  final String name;
  final String description;
  final IconData icon;
  final Color color;
}

class _Document {
  _Document({
    required this.title,
    required this.excerpt,
    required this.workspace,
    required this.updated,
    required this.icon,
    required this.color,
    this.favorite = false,
    this.shared = false,
    this.deleted = false,
  });

  String title;
  String excerpt;
  final String workspace;
  String updated;
  final IconData icon;
  final Color color;
  bool favorite;
  final bool shared;
  final bool deleted;
}
