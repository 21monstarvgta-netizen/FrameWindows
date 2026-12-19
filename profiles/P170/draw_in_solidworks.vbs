Option Explicit
Dim fs, sw, doc, drawingPath, macroPath, statusPath, assemblyPath, openError, openWarning, macroError, ran, status, createdApp
openError = 0
openWarning = 0
Set fs = CreateObject("Scripting.FileSystemObject")
drawingPath = WScript.Arguments(0)
macroPath = WScript.Arguments(1)
statusPath = WScript.Arguments(2)
assemblyPath = WScript.Arguments(3)
On Error Resume Next
Set sw = GetObject(, "SldWorks.Application")
If Err.Number <> 0 Or sw Is Nothing Then
  Err.Clear
  Set sw = CreateObject("SldWorks.Application")
  If Err.Number <> 0 Or sw Is Nothing Then
    WScript.Echo "ERROR|SolidWorks could not be started: " & Err.Description
    WScript.Quit 1
  End If
  createdApp = True
  sw.UserControl = True
  sw.Visible = True
  WScript.Sleep 5000
End If
Err.Clear
Dim model13, loaded13, expected13, active13, options13
Set model13 = sw.GetOpenDocumentByName(assemblyPath)
If model13 Is Nothing Then
  Err.Clear
  Set model13 = sw.OpenDoc(assemblyPath,2)
End If
If model13 Is Nothing Then
  WScript.Echo "ERROR|Open the source assembly in SolidWorks"
  WScript.Quit 1
End If
If StrComp(model13.GetPathName,assemblyPath,1)<>0 Then
  WScript.Echo "ERROR|Assembly path mismatch"
  WScript.Quit 1
End If
Err.Clear
If model13.GetLightWeightComponentCount>0 Then
  loaded13=model13.ResolveAllLightWeightComponents(True)
  If model13.GetLightWeightComponentCount>0 Then
    WScript.Echo "ERROR|Resolve lightweight assembly components first"
    WScript.Quit 1
  End If
End If
Err.Clear
If drawingPath="" Then drawingPath=Left(assemblyPath,InStrRev(assemblyPath,".")) & "SLDDRW"
If fs.FileExists(statusPath) Then fs.DeleteFile statusPath,True
Set doc=Nothing
If fs.FileExists(drawingPath) And StrComp(fs.GetBaseName(drawingPath),fs.GetBaseName(assemblyPath),1)=0 Then
  Set doc=sw.GetOpenDocumentByName(drawingPath)
  If doc Is Nothing Then
    Err.Clear
    Set options13=sw.GetOpenDocSpec(drawingPath)
    options13.LightWeight=False
    options13.UseLightWeightDefault=False
    Set doc=sw.OpenDoc7(options13)
    If doc Is Nothing Then Set doc=sw.OpenDoc(drawingPath,3)
  End If
  If Not doc Is Nothing Then
    If StrComp(doc.GetPathName,drawingPath,1)<>0 Then Set doc=Nothing
  End If
End If
If doc Is Nothing Then Set doc=model13
expected13=doc.GetPathName
Err.Clear
Set active13=sw.ActiveDoc
If active13 Is Nothing Then
  Set active13=sw.ActivateDoc(doc.GetTitle)
ElseIf StrComp(active13.GetPathName,expected13,1)<>0 Then
  Set active13=sw.ActivateDoc(doc.GetTitle)
End If
Err.Clear
Set active13=sw.ActiveDoc
If active13 Is Nothing Then
  WScript.Echo "ERROR|Cannot activate document"
  WScript.Quit 1
End If
If StrComp(active13.GetPathName,expected13,1)<>0 Or Err.Number<>0 Then
  WScript.Echo "ERROR|Wrong active document"
  WScript.Quit 1
End If
Err.Clear
ran = sw.RunMacro(macroPath, fs.GetBaseName(macroPath), "main")
If Err.Number <> 0 Or Not ran Then
  WScript.Echo "ERROR|SolidWorks could not start the macro: " & Err.Description & " " & macroError
  WScript.Quit 1
End If
If Not fs.FileExists(statusPath) Then
  WScript.Echo "ERROR|Macro did not report a result"
  WScript.Quit 1
End If
Set status = fs.OpenTextFile(statusPath, 1, False)
Dim answer, issue, manualFit
answer = Trim(status.ReadAll)
status.Close
If Left(answer,3)="OK|" Then
  Err.Clear
  FinishTable sw.ActiveDoc, Split(answer,"|")(1)
  If Err.Number<>0 Then
    issue=Err.Description
    Err.Clear
    answer="ERROR|BOM: " & issue
    Set status=fs.CreateTextFile(statusPath,True,False)
    status.WriteLine answer
    status.Close
    WScript.Echo answer
    WScript.Quit 1
  End If
End If
If Left(answer,3)="OK|" And WScript.Arguments.Count>4 Then
  Dim fontRan
  Err.Clear
  fontRan=sw.RunMacro(WScript.Arguments(4),"WindowFont","main")
  Err.Clear
End If
If manualFit Then
  answer=answer & "|CHECK_LAYOUT"
  Set status=fs.CreateTextFile(statusPath,True,False)
  status.WriteLine answer
  status.Close
End If
WScript.Echo answer

Function IsSection(ByVal value)
  Dim pattern
  Set pattern=New RegExp
  pattern.Global=True
  pattern.Pattern="<[^>]*>"
  IsSection=(InStr(1,Trim(Replace(pattern.Replace(CStr(value),""),ChrW(160)," ")),"Профиль ",1)=1)
End Function

Function NumberIn(ByVal value)
  Dim rx, m, sep
  Set rx=New RegExp
  rx.Global=True
  rx.Pattern="<[^>]*>"
  value=Trim(rx.Replace(CStr(value),""))
  rx.Pattern="^[0-9]+([.,][0-9]+)?"
  Set m=rx.Execute(value)
  NumberIn=0
  If m.Count>0 Then
    sep=Mid(CStr(1.5),2,1)
    NumberIn=CDbl(Replace(Replace(m(0).Value,",",sep),".",sep))
  End If
End Function

Function Metres(ByVal mm,ByVal qty)
  Metres=Round(CDbl(mm)*CDbl(qty)/1000,6)
End Function

Function RoomBelow(ByVal drawing,ByVal xLeft,ByVal xRight)
  Dim file,den,limit,parts,scale,topCenter,midHeight,frontWidth,sideWidth,frontX,margin
  Set file=fs.OpenTextFile(statusPath,1,False)
  den=CLng(Split(Trim(file.ReadAll),"|")(3))
  file.Close
  Set file=fs.OpenTextFile(fs.BuildPath(fs.GetParentFolderName(statusPath),"layout_r8.txt"),1,False)
  parts=Split(Trim(file.ReadAll),"|")
  file.Close
  scale=0.001/den
  frontWidth=NumberIn(parts(0))*scale
  sideWidth=NumberIn(parts(1))*scale
  midHeight=NumberIn(parts(2))*scale
  frontX=(0.594-0.105-frontWidth)/2+0.035
  margin=0.032
  limit=0.42*0.51+midHeight/2+margin
  If xLeft<frontX+frontWidth/2+0.023 And xRight>frontX-frontWidth/2-0.023 Then limit=limit+0.045+sideWidth
  RoomBelow=0.41-limit
End Function

Sub FinishTable(ByVal drawing,ByVal sheetName)
  Dim sheetView,t,fmt,r,c,a,b,part,qty,mm,total1,total2,group,mainQty,firstMain,firstBar
  Dim ann,wide,tall,space,xPos,rowH,ok,values
  If drawing.GetType<>3 Then Err.Raise 5,"R8","No drawing"
  If drawing.GetCurrentSheet.GetName<>sheetName Then Err.Raise 5,"R8","Wrong sheet"
  Set sheetView=drawing.GetFirstView
  Set t=sheetView.GetFirstTableAnnotation
  Do Until t Is Nothing
    If t.Type=2 And t.ColumnCount=6 Then Exit Do
    Set t=t.GetNext
  Loop
  If t Is Nothing Then Err.Raise 5,"R8","No profile table"
  Dim ann26,old26,err26,msg26
  Set ann26=t.GetAnnotation
  old26=ann26.Visible
  On Error Resume Next
  ann26.Visible=3
  Err.Clear
  Fill26 drawing,t
  err26=Err.Number:msg26=Err.Description
  ann26.Visible=old26
  On Error GoTo 0
  If err26<>0 Then Err.Raise err26,"BOM",msg26
  drawing.EditRebuild3
End Sub
Sub Fill26(ByVal drawing,ByVal t)
  Dim fmt,r,c,a,b,part,qty,mm,total1,total2,group,mainQty,firstMain,firstBar
  Dim ann,wide,tall,space,xPos,rowH,ok,values
  Dim split17,early17,hasBar17
  split17=-1:early17=-1:hasBar17=False
  firstMain=-1:firstBar=t.RowCount:mainQty=0
  For r=3 To t.RowCount-1
    If IsSection(t.DisplayedText(r,0)) Then
      If firstMain<0 Then
        firstMain=r
      Else
        hasBar17=True
        If firstBar=t.RowCount Then firstBar=r
      End If
    ElseIf NumberIn(t.DisplayedText(r,2))>0 Then
      If firstMain<0 Then
        If early17<0 Then early17=r
      ElseIf r<firstBar Then
        If mainQty=12 Then
          firstBar=r:split17=r
        Else
          mainQty=mainQty+NumberIn(t.DisplayedText(r,3))
        End If
      End If
    End If
  Next
  If firstMain<3 Or mainQty<>12 Then Err.Raise 5,"R17","Check the 12 frame members"
  If split17<0 And Not hasBar17 And early17<0 And NumberIn(t.DisplayedText(2,4))>0 Then Err.Raise 5,"R17","Check missing divider rows"
  If hasBar17 And split17<0 Then t.Text(firstBar,0)="Профиль P370-50"
  t.Text(2,0)="Общая длина Профиль P370-50, м"
  If t.GetColumnType(4)<>0 Then
    If Not t.SetColumnType(4,0) Then Err.Raise 5,"R8","Cannot set metre column"
  End If
  t.Text(0,4)="Всего, м"
  Dim cutsMain,cutsBar
  cutsMain=0:cutsBar=0
  total1=0:total2=0
  Set values=CreateObject("Scripting.Dictionary")
  For r=t.RowCount-1 To 3 Step -1
    If Not IsSection(t.DisplayedText(r,0)) Then
      mm=NumberIn(t.DisplayedText(r,2))
      qty=NumberIn(t.DisplayedText(r,3))
      If mm>0 And qty>0 Then

        values.Add r,Metres(mm,qty)
        If r>firstMain And r<firstBar Then cutsMain=cutsMain+qty Else cutsBar=cutsBar+qty
        If r>firstMain And r<firstBar Then total1=total1+mm*qty Else total2=total2+mm*qty
      Else
        t.Text(r,4)="-"
        If Len(Trim(t.DisplayedText(r,1)))=0 And mm=0 Then t.RowHidden(r)=True
      End If
    End If
  Next
  values.Add 1,Metres(total1,1)
  values.Add 2,Metres(total2,1)
  For Each r In values.Keys
    t.Text(CLng(r),4)=CStr(values(r))
  Next
  If Not t.InsertColumn2(2,5,"Нарезка",0) Then Err.Raise 5,"R10","Cannot insert cutting column"
  t.Text(0,5)="Нарезка"
  t.Text(1,5)=CStr(cutsMain)
  t.Text(2,5)=CStr(cutsBar)
  For Each r In values.Keys
    If Abs(NumberIn(t.DisplayedText(CLng(r),4))-values(r))>0.000001 Then Err.Raise 5,"R17","Metre value mismatch at row " & r
  Next
  If split17>=0 Then AddDividerTitle17 t,split17
  If early17>=0 Then
    AddDividerTitle17 t,early17
    firstMain=firstMain+1:firstBar=firstBar+1
  End If
  Set ann=t.GetAnnotation
  t.Anchored=False
  t.AnchorType=2
  Set fmt=t.GetTextFormat
  fmt.CharHeightInPts=18
  ok=t.SetTextFormat(False,fmt)

  t.SetCellTextOrientation 0,0,False,False,0
  t.SetCellTextOrientation 0,3,False,False,0
  Dim widths,visibleRows,pass,maxChars,target,extra
  visibleRows=0:maxChars=0
  Dim rowCount26,colCount26
  rowCount26=t.RowCount
  colCount26=t.ColumnCount
  For c=0 To colCount26-1
    ok=t.SetCellTextFormat(0,c,False,fmt)
    ok=t.SetLockColumnWidth(c,False)
  Next
  For r=0 To rowCount26-1
    If Not t.RowHidden(r) Then visibleRows=visibleRows+1
    If r>=3 And r<>firstMain And r<>firstBar Then
      If Len(t.DisplayedText(r,1))>maxChars Then maxChars=Len(t.DisplayedText(r,1))
    End If
    ok=t.SetLockRowHeight(r,False)
    ok=t.SetRowVerticalGap(r,0.00001)
  Next
  xPos=0.584
  extra=0
  If maxChars>20 Then extra=(maxChars-20)*0.0025
  If extra>0.04 Then extra=0.04
  For pass=0 To 2
    widths=Array(0.016,0.062+extra,0.025,0.016,0.025,0.025,0.032)
    If pass=2 Then widths=Array(0.014,0.052+extra,0.024,0.014,0.024,0.023,0.03)
    wide=0
    For c=0 To t.ColumnCount-1
      If pass<>1 Then ok=t.SetColumnWidth(c,CDbl(widths(c)),0)
      wide=wide+t.GetColumnWidth(c)
    Next
    space=RoomBelow(drawing,xPos-wide,xPos)
    target=(space-0.01)/(visibleRows-1)
    If target>0.007 Then target=0.007
    If target<0.0058 Or pass>0 Then target=0.0058
    For r=0 To t.RowCount-1
      rowH=target
      If r=0 Then rowH=0.008
      ok=t.SetRowHeight(r,rowH,0)
    Next
    tall=0:wide=0
    For c=0 To t.ColumnCount-1
      wide=wide+t.GetColumnWidth(c)
    Next
    For r=0 To t.RowCount-1
      If Not t.RowHidden(r) Then tall=tall+t.GetRowHeight(r)
    Next
    space=RoomBelow(drawing,xPos-wide,xPos)
    If tall<=space Then Exit For
  Next
  manualFit=(tall>space)
  If Not ann.SetPosition2(xPos,0.41,0) Then Err.Raise 5,"R8","Cannot position table"
  If t.ColumnCount<>7 Or NumberIn(t.DisplayedText(1,5))<>cutsMain Or NumberIn(t.DisplayedText(2,5))<>cutsBar Then Err.Raise 5,"R10","Cut count mismatch"
End Sub
Sub AddDividerTitle17(ByVal tbl, ByVal atRow)
  If atRow<0 Or atRow>=tbl.RowCount Then Exit Sub
  If Not tbl.InsertRow(2,atRow) Then Err.Raise 5,"R17","Metres calculated. Check divider heading."
  tbl.MergeCells atRow,0,atRow,tbl.ColumnCount-1
  tbl.Text(atRow,0)="Профиль P370-50"
End Sub

