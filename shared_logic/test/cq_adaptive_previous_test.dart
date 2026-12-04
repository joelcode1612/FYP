import 'package:test/test.dart';
import 'package:shared_logic/src/domain/entities/customer_questionnaire.dart';
void main(){
  final manifestOrder=[
    {'slot_id':'a','verdict':'SHOWN','event_id':'ea'},
    {'slot_id':'b','verdict':'SHOWN','event_id':'eb'},
    {'slot_id':'c','verdict':'SHOWN','event_id':'ec'},
  ];
  test('previous follows actual adaptive order, not manifest order',(){
    expect(CqSession.previousDeliveredQuestion(['c','a','b'],manifestOrder,'b'),'a');
    expect(CqSession.previousDeliveredQuestion(['c','a','b'],manifestOrder,'a'),'c');
    expect(CqSession.previousDeliveredQuestion(['c','a','b'],manifestOrder,'c'),isNull);
  });
  test('new pending question returns latest delivered effective answer',(){
    expect(CqSession.previousDeliveredQuestion(['c','a','b'],manifestOrder,'new'),'b');
  });
  test('invalidated and unshown answers cannot return through previous',(){
    final rows=[...manifestOrder.take(2),{'slot_id':'c','verdict':'NOT_SHOWN','event_id':null}];
    expect(CqSession.previousDeliveredQuestion(['c','a','b'],rows,'a'),isNull);
    expect(CqSession.previousDeliveredQuestion(['c','a','b','b'],rows,'new'),'b');
  });
}
