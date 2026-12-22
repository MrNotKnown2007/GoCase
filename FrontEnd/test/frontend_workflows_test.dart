import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' show PointerDeviceKind;

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gocase/services/api_service.dart';
import 'package:gocase/models/editor_models.dart';
import 'package:gocase/pages/page_editor_page.dart';
import 'package:gocase/pages/workspace_home_page.dart';
import 'package:gocase/pages/table_editor.dart';
import 'package:gocase/pages/library_page.dart';
import 'package:gocase/pages/access_page.dart';
import 'package:gocase/pages/profile_page.dart';

class FakeApi implements HttpClientAdapter {
  final calls = <RequestOptions>[];
  final blocks = <Map<String, dynamic>>[
    {
      'id': 'b1',
      'page_id': 'p',
      'type': 'text',
      'content': {'text': 'Первый блок'},
      'position': 0,
    },
    {
      'id': 'b2',
      'page_id': 'p',
      'type': 'text',
      'content': {'text': 'Второй блок', 'column': 1},
      'position': 1,
    },
  ];
  bool failSave = false;
  bool restored = false;
  bool nested = false;
  bool deleted = false;
  bool failCell = false;
  final page = {
    'id': 'p',
    'workspace_id': 'w',
    'title': 'Документ',
    'parent_id': null,
    'role': 'owner',
    'is_private': false,
  };
  final table = <String, dynamic>{
    'id': 't',
    'name': 'Задачи',
    'appearance': {},
    'columns': [
      {'id': 'c1', 'name': 'Количество', 'type': 'number', 'options': []},
      {
        'id': 'c2',
        'name': 'Статус',
        'type': 'select',
        'options': ['Готово', 'В работе'],
      },
      {'id': 'c3', 'name': 'Дата', 'type': 'date', 'options': []},
    ],
    'rows': [
      {
        'id': 'r1',
        'cells': <String, dynamic>{
          'c1': 2,
          'c2': 'В работе',
          'c3': '2026-12-18',
        },
      },
    ],
  };
  @override
  Future<ResponseBody> fetch(
    RequestOptions o,
    Stream<Uint8List>? stream,
    Future<void>? cancelFuture,
  ) async {
    calls.add(o);
    dynamic data = {};
    var status = 200;
    if (o.path == '/auth/jwt/login') {
      data = {'access_token': 'test', 'refresh_token': 'refresh'};
    } else if (o.path == '/users/me') {
      data = {'id': 'u', 'email': 'test@example.com', 'full_name': 'Тест'};
    } else if (o.path == '/workspaces') {
      data = [
        {'id': 'w', 'name': 'Пространство', 'role': 'owner'},
      ];
    } else if (o.path == '/workspaces/w/pages') {
      data = deleted
          ? []
          : [
              page,
              {
                ...page,
                'id': 'p2',
                'title': 'Второй документ',
                if (nested) 'parent_id': 'p',
              },
              if (restored)
                {...page, 'id': 'restored', 'title': 'Восстановленная'},
            ];
    } else if (o.path == '/workspaces/w/members') {
      data = [
        {
          'user_id': 'other',
          'email': 'other@example.com',
          'role': 'reader',
          'accepted': true,
        },
      ];
    } else if (o.path == '/pages/p' || o.path == '/pages/p2') {
      if (o.method == 'DELETE' && o.path == '/pages/p') deleted = true;
      if (o.method == 'PATCH') page.addAll(Map<String, dynamic>.from(o.data));
      data = {
        ...page,
        'id': o.path.split('/').last,
        if (nested && o.path == '/pages/p2') ...{
          'parent_id': 'p',
          'title': 'Второй документ',
        },
      };
    } else if (o.path.endsWith('/blocks/order')) {
      final ids = List<String>.from(o.data['block_ids']);
      blocks.sort(
        (a, b) => ids.indexOf(a['id']).compareTo(ids.indexOf(b['id'])),
      );
      data = [];
    } else if (o.path.endsWith('/blocks') && o.method == 'GET') {
      data = blocks;
    } else if (o.path.endsWith('/blocks') && o.method == 'POST') {
      final b = {
        'id': 'b${blocks.length + 1}',
        'page_id': 'p',
        ...Map<String, dynamic>.from(o.data),
        'position': blocks.length,
      };
      blocks.add(b);
      data = b;
      status = 201;
    } else if (o.path.startsWith('/blocks/')) {
      if (failSave) {
        status = 503;
      } else {
        final b = blocks.firstWhere((b) => b['id'] == o.path.split('/').last);
        if (o.method == 'PATCH') b['content'] = o.data['content'];
        if (o.method == 'DELETE') blocks.remove(b);
        data = b;
      }
    } else if (o.path == '/tables/t') {
      if (o.method == 'PATCH') table.addAll(Map<String, dynamic>.from(o.data));
      data = table;
    } else if (o.path.contains('/cells/')) {
      if (failCell) {
        status = 503;
      } else {
        table['rows'][0]['cells'][o.path.split('/').last] = o.data['value'];
      }
      data = {};
    } else if (o.path == '/pages/p/restore') {
      restored = true;
    } else if (o.path == '/favorites' || o.path == '/invitations') {
      data = [];
    } else if (o.path == '/search' || o.path == '/documents') {
      data = {
        'items': [
          {
            ...page,
            'page_id': 'p',
            'kind': 'page',
            'workspace_name': 'Пространство',
            'matches': [
              {'text': 'Найденное содержимое'},
            ],
          },
        ],
        'total': 1,
      };
    }
    return ResponseBody.fromString(
      jsonEncode(data),
      status,
      headers: {
        Headers.contentTypeHeader: ['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  late FakeApi api;
  setUp(() async {
    api = FakeApi();
    ApiService.instance.useTestTransport(api);
    await ApiService.instance.login('test@example.com', 'password');
  });
  Future<void> mount(
    WidgetTester tester,
    Widget widget, {
    Size size = const Size(1400, 1000),
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('ru'),
        supportedLocales: const [Locale('ru'), Locale('en')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        home: Scaffold(body: widget),
      ),
    );
    await tester.pumpAndSettle();
  }

  Widget editor({String role = 'owner'}) => PageEditorPage(
    page: PageRecord.fromJson({...api.page, 'role': role}),
    onBack: () {},
    onDeleteRequested: () {},
  );

  testWidgets(
    'editor loads both columns and keeps text on vertical/horizontal move',
    (tester) async {
      await mount(tester, editor());
      expect(find.text('Первый блок'), findsOneWidget);
      expect(find.text('Второй блок'), findsOneWidget);
      await tester.enterText(
        find.widgetWithText(TextField, 'Первый блок'),
        'Новый текст',
      );
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Действия блока').first);
      await tester.pumpAndSettle();
      await tester.tap(find.text('В правую колонку'));
      await tester.pumpAndSettle();
      expect(
        api.blocks.firstWhere((b) => b['id'] == 'b1')['content']['text'],
        'Новый текст',
      );
      expect(
        api.blocks.firstWhere((b) => b['id'] == 'b1')['content']['column'],
        1,
      );
      expect(api.calls.any((r) => r.path.endsWith('/blocks/order')), isTrue);
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets('drag handle moves a block to another column', (tester) async {
    await mount(tester, editor());
    final handle = find.byType(Draggable<String>).first;
    final target = find.byType(DragTarget<String>).last;
    final gesture = await tester.startGesture(tester.getCenter(handle));
    await gesture.moveTo(tester.getCenter(target));
    await tester.pump();
    await gesture.up();
    await tester.pumpAndSettle();
    expect(api.calls.any((r) => r.path.endsWith('/blocks/order')), isTrue);
    expect(
      api.blocks.firstWhere((b) => b['id'] == 'b1')['content']['column'],
      1,
    );
  });
  testWidgets('narrow editor shows right-column blocks; reader cannot edit', (
    tester,
  ) async {
    await mount(tester, editor(role: 'reader'), size: const Size(430, 850));
    expect(find.text('Второй блок'), findsOneWidget);
    expect(find.byTooltip('Добавить блок'), findsNothing);
    expect(
      tester
          .widgetList<TextField>(find.byType(TextField))
          .every((w) => w.readOnly),
      isTrue,
    );
    expect(tester.takeException(), isNull);
  });
  testWidgets('failed save keeps edited text and can be retried', (
    tester,
  ) async {
    await mount(tester, editor());
    api.failSave = true;
    await tester.enterText(
      find.widgetWithText(TextField, 'Первый блок'),
      'Не терять',
    );
    await tester.pump(const Duration(milliseconds: 600));
    await tester.pumpAndSettle();
    expect(find.text('Не сохранено'), findsOneWidget);
    expect(find.text('Не терять'), findsOneWidget);
    api.failSave = false;
    await tester.tap(find.text('Повторить'));
    await tester.pumpAndSettle();
    expect(api.blocks.first['content']['text'], 'Не терять');
    expect(find.text('Сохранено'), findsOneWidget);
  });
  testWidgets('block creation renders the returned block', (tester) async {
    await mount(tester, editor());
    await tester.tap(find.byTooltip('Добавить блок'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Заголовок'));
    await tester.pumpAndSettle();
    expect(api.blocks.length, 3);
    expect(find.byType(TextField), findsNWidgets(4));
  });
  testWidgets(
    'number validation and select values are sent with correct types',
    (tester) async {
      await mount(
        tester,
        TableEditor(tableId: 't', writable: true, onChanged: () {}),
      );
      await tester.enterText(find.byKey(const ValueKey('cell-c1')), 'abc');
      await tester.pump(const Duration(milliseconds: 650));
      expect(find.textContaining('Введите конечное число'), findsOneWidget);
      await tester.enterText(find.byKey(const ValueKey('cell-c1')), '3,5');
      await tester.pump(const Duration(milliseconds: 650));
      await tester.pumpAndSettle();
      expect(api.table['rows'][0]['cells']['c1'], 3.5);
      expect(find.byType(AlertDialog), findsNothing);
      await tester.tap(find.byType(DropdownButton<String>));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Готово').last);
      await tester.pumpAndSettle();
      expect(api.table['rows'][0]['cells']['c2'], 'Готово');
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets('search renders server matches and trash restores page', (
    tester,
  ) async {
    await mount(tester, LibraryPage(onOpen: (_) async {}));
    await tester.tap(find.text('Поиск'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'текст');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(
      api.calls.any(
        (r) => r.path == '/search' && r.queryParameters['q'] == 'текст',
      ),
      isTrue,
    );
    expect(find.textContaining('Найденное содержимое'), findsOneWidget);
    await tester.tap(find.text('Корзина'));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(PopupMenuButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Восстановить страницу'));
    await tester.pumpAndSettle();
    expect(
      api.calls.any((r) => r.path == '/pages/p/restore' && r.method == 'POST'),
      isTrue,
    );
  });
  testWidgets('membership invitation includes selected role', (tester) async {
    await mount(tester, const AccessPage(id: 'w', owner: true));
    await tester.enterText(find.byType(TextField), 'new@example.com');
    await tester.tap(find.text('Пригласить'));
    await tester.pumpAndSettle();
    final request = api.calls.lastWhere((r) => r.path.endsWith('/invitations'));
    expect(request.data, {'email': 'new@example.com', 'role': 'reader'});
  });
  testWidgets('profile saves and checks password confirmation', (tester) async {
    await mount(tester, ProfilePage(onSessionEnded: () {}));
    await tester.enterText(find.byType(TextField).first, 'Новое имя');
    await tester.tap(find.text('Сохранить профиль'));
    await tester.pumpAndSettle();
    expect(
      api.calls.any(
        (r) =>
            r.path == '/users/me' &&
            r.method == 'PATCH' &&
            r.data['full_name'] == 'Новое имя',
      ),
      isTrue,
    );
    await tester.tap(find.text('Изменить пароль'));
    await tester.pumpAndSettle();
    expect(api.calls.where((r) => r.path == '/users/change-password'), isEmpty);
  });
  testWidgets(
    'workspace opens multiple editors side by side without layout errors',
    (tester) async {
      await mount(
        tester,
        WorkspaceHomePage(
          profile: ApiService.instance.currentUser!,
          onLogout: (_) async {},
        ),
        size: const Size(1600, 1000),
      );
      await tester.tap(find.text('Документ'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Второй документ'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Документы рядом'));
      await tester.pumpAndSettle();
      expect(find.byType(PageEditorPage), findsNWidgets(2));
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets('mouse drag supports down, up, right and left with saved order', (
    tester,
  ) async {
    api.blocks[1]['content'] = {'text': 'Второй блок', 'column': 0};
    await mount(tester, editor());
    Future<void> drag(String id, int targetIndex) async {
      final handle = find.descendant(
        of: find.byKey(ValueKey(id)),
        matching: find.byType(Draggable<String>),
      );
      final from = tester.getCenter(handle);
      final to = tester.getCenter(
        find.byType(DragTarget<String>).at(targetIndex),
      );
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: from);
      await mouse.down(from);
      await mouse.moveTo(from + const Offset(12, 12));
      await tester.pump();
      await mouse.moveTo(to);
      await tester.pump();
      await mouse.up();
      await mouse.removePointer();
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    }

    await drag('b1', 2);
    expect(api.blocks.map((b) => b['id']), ['b2', 'b1']);
    await drag('b1', 0);
    expect(api.blocks.map((b) => b['id']), ['b1', 'b2']);
    await drag('b1', 3);
    expect(
      api.blocks.firstWhere((b) => b['id'] == 'b1')['content']['column'],
      1,
    );
    await drag('b1', 0);
    expect(api.blocks.first['id'], 'b1');
    expect(api.blocks.first['content']['column'], 0);
  });

  testWidgets('block foreground and background colors preserve content', (
    tester,
  ) async {
    await mount(tester, editor());
    for (final entry in {
      'Цвет текста': 'Фиолетовый',
      'Цвет фона': 'Светло-жёлтый',
    }.entries) {
      await tester.tap(find.byTooltip('Действия блока').first);
      await tester.pumpAndSettle();
      await tester.tap(find.text(entry.key));
      await tester.pumpAndSettle();
      await tester.tap(find.text(entry.value));
      await tester.pumpAndSettle();
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pumpAndSettle();
    }
    expect(api.blocks.first['content']['text'], 'Первый блок');
    expect(api.blocks.first['content']['style'], {
      'text_color': '#6B4EFF',
      'background_color': '#FFF3CD',
    });
  });

  testWidgets('file block removal requires confirmation and disappears', (
    tester,
  ) async {
    api.blocks.first['content'] = {
      'file_id': 'f',
      'name': 'check.txt',
      'url': '/files/f/content',
    };
    await mount(tester, editor());
    await tester.tap(find.byTooltip('Действия блока').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Удалить блок'));
    await tester.pumpAndSettle();
    expect(api.calls.where((r) => r.method == 'DELETE'), isEmpty);
    await tester.tap(find.text('Подтвердить'));
    await tester.pumpAndSettle();
    expect(
      api.calls.any((r) => r.method == 'DELETE' && r.path == '/blocks/b1'),
      isTrue,
    );
    expect(find.text('check.txt'), findsNothing);
  });

  testWidgets('calendar selection saves ISO date and clear removes value', (
    tester,
  ) async {
    await mount(
      tester,
      TableEditor(tableId: 't', writable: true, onChanged: () {}),
    );
    await tester.tap(find.byKey(const ValueKey('cell-c3')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('19').last);
    await tester.tap(find.text('ОК'));
    await tester.pumpAndSettle();
    expect(api.table['rows'][0]['cells']['c3'], '2026-12-19');
    await tester.tap(find.byTooltip('Очистить дату'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(api.calls.where((r) => r.path.contains('/cells/')).last.data, {
      'value': null,
    });
    expect(api.table['rows'][0]['cells']['c3'], null);
  });

  testWidgets('table appearance persists stripe and border settings', (
    tester,
  ) async {
    await mount(
      tester,
      TableEditor(tableId: 't', writable: true, onChanged: () {}),
    );
    await tester.tap(find.byTooltip('Внешний вид таблицы'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Чередование строк'));
    await tester.tap(find.text('Границы ячеек'));
    await tester.tap(find.text('Сохранить'));
    await tester.pumpAndSettle();
    expect(api.table['appearance'], {'striped': true, 'show_borders': false});
    expect(tester.takeException(), isNull);
  });

  testWidgets('submitting search switches category and opens server result', (
    tester,
  ) async {
    Map<String, dynamic>? opened;
    await mount(tester, LibraryPage(onOpen: (p) async => opened = p));
    await tester.enterText(find.byType(TextField), 'Первый');
    await tester.tap(find.byTooltip('Найти'));
    await tester.pumpAndSettle();
    expect(
      tester
          .widget<ChoiceChip>(find.widgetWithText(ChoiceChip, 'Поиск'))
          .selected,
      isTrue,
    );
    await tester.tap(find.text('Документ'));
    await tester.pumpAndSettle();
    expect(opened?['id'], 'p');
  });

  testWidgets('profile and membership routes return to workspace', (
    tester,
  ) async {
    await mount(
      tester,
      WorkspaceHomePage(
        profile: ApiService.instance.currentUser!,
        onLogout: (_) async {},
      ),
    );
    await tester.tap(find.text('Профиль'));
    await tester.pumpAndSettle();
    expect(find.byType(ProfilePage), findsOneWidget);
    await tester.tap(find.byTooltip('Назад'));
    await tester.pumpAndSettle();
    expect(find.byType(ProfilePage), findsNothing);
    await tester.tap(find.byType(PopupMenuButton<String>).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Участники'));
    await tester.pumpAndSettle();
    expect(find.byType(AccessPage), findsOneWidget);
    await tester.tap(find.byTooltip('Назад'));
    await tester.pumpAndSettle();
    expect(find.byType(AccessPage), findsNothing);
    expect(tester.takeException(), isNull);
  });
  testWidgets(
    'restoring from library refreshes sidebar without reloading app',
    (tester) async {
      await mount(
        tester,
        WorkspaceHomePage(
          profile: ApiService.instance.currentUser!,
          onLogout: (_) async {},
        ),
      );
      expect(find.text('Восстановленная'), findsNothing);
      await tester.tap(find.text('Документы и поиск'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Корзина'));
      await tester.pumpAndSettle();
      final menu = find.descendant(
        of: find.byType(LibraryPage),
        matching: find.byType(PopupMenuButton<String>),
      );
      await tester.tap(menu);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Восстановить страницу'));
      await tester.pumpAndSettle();
      expect(find.text('Восстановленная'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets('subpages open from page body', (tester) async {
    String? opened;
    await mount(
      tester,
      PageEditorPage(
        page: PageRecord.fromJson(api.page),
        onBack: () {},
        onDeleteRequested: () {},
        children: [
          PageRecord.fromJson({
            ...api.page,
            'id': 'child',
            'title': 'Дочерняя страница',
            'parent_id': 'p',
          }),
        ],
        onOpenPage: (id) => opened = id,
      ),
    );
    await tester.tap(find.text('Дочерняя страница'));
    expect(opened, 'child');
  });

  testWidgets('list has a bullet for each item and Enter adds another', (
    tester,
  ) async {
    api.blocks[0]['type'] = 'list';
    api.blocks[0]['content'] = {'text': 'Один\nДва\nТри'};
    await mount(
      tester,
      PageEditorPage(
        page: PageRecord.fromJson(api.page),
        onBack: () {},
        onDeleteRequested: () {},
      ),
    );
    expect(find.text('•'), findsNWidgets(3));
    await tester.tap(find.text('Два'));
    await tester.testTextInput.receiveAction(TextInputAction.next);
    await tester.pumpAndSettle();
    expect(find.text('•'), findsNWidgets(4));
    await tester.pump(const Duration(milliseconds: 500));
    await tester.pumpAndSettle();
    expect(api.blocks[0]['content']['text'], 'Один\nДва\n\nТри');
    expect(tester.takeException(), isNull);
  });

  testWidgets('table uses full width and edits cells without dialog', (
    tester,
  ) async {
    api.blocks[0]['type'] = 'table';
    api.blocks[0]['table_id'] = 't';
    await mount(
      tester,
      PageEditorPage(
        page: PageRecord.fromJson(api.page),
        onBack: () {},
        onDeleteRequested: () {},
      ),
    );
    expect(tester.getSize(find.byType(TableEditor)).width, greaterThan(900));
    await tester.enterText(find.byKey(const ValueKey('cell-c1')), '7');
    expect(find.byType(AlertDialog), findsNothing);
    await tester.pump(const Duration(milliseconds: 650));
    await tester.pumpAndSettle();
    expect(api.table['rows'][0]['cells']['c1'], 7);
    expect(tester.takeException(), isNull);
  });

  testWidgets('parent deletion waits for unsaved child edits', (tester) async {
    api.nested = true;
    await mount(
      tester,
      WorkspaceHomePage(
        profile: ApiService.instance.currentUser!,
        onLogout: (_) async {},
      ),
    );
    Future<void> tap(Finder target) async {
      await tester.tap(target);
      await tester.pumpAndSettle();
    }

    Future<void> deleteParent() async {
      await tap(find.byTooltip('Страница'));
      await tap(find.text('Переместить в корзину'));
      await tap(find.text('Подтвердить'));
    }

    await tap(find.text('Документ'));
    await tap(find.text('Второй документ').first);
    api.failSave = true;
    await tester.enterText(
      find.widgetWithText(TextField, 'Первый блок'),
      'Не терять',
    );
    await tester.pump(const Duration(milliseconds: 600));
    await tester.pumpAndSettle();
    expect(find.text('Не сохранено'), findsOneWidget);
    await tap(find.text('Документ').first);
    await deleteParent();
    expect(api.deleted, isFalse);
    expect(api.calls.where((o) => o.method == 'DELETE'), isEmpty);
    await tap(find.text('Второй документ').first);
    expect(find.text('Не терять'), findsOneWidget);
    api.failSave = false;
    await tap(find.text('Документ').first);
    await deleteParent();
    expect(api.blocks.first['content']['text'], 'Не терять');
    expect(api.deleted, isTrue);
    expect(find.byType(PageEditorPage, skipOffstage: false), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'cell draft survives a failed write and retries without retyping',
    (tester) async {
      await mount(
        tester,
        TableEditor(tableId: 't', writable: true, onChanged: () {}),
      );
      api.failCell = true;
      await tester.enterText(find.byKey(const ValueKey('cell-c1')), '377');
      await tester.pump(const Duration(milliseconds: 650));
      await tester.pumpAndSettle();
      expect(api.table['rows'][0]['cells']['c1'], 2);
      expect(find.textContaining('Нажмите для повтора'), findsOneWidget);
      expect(
        tester
            .widget<TextField>(find.byKey(const ValueKey('cell-c1')))
            .controller!
            .text,
        '377',
      );
      api.failCell = false;
      await tester.tap(find.textContaining('Нажмите для повтора'));
      await tester.pumpAndSettle();
      expect(api.table['rows'][0]['cells']['c1'], 377);
      expect(find.byType(AlertDialog), findsNothing);
      expect(api.calls.where((o) => o.path.contains('/cells/')), hasLength(2));
    },
  );
}
