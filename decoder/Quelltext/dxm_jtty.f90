! dxm_jtty – Empfang und Tonfolge für JTTY in DX Expedition.
!
! Decoder und Kodierung stammen unverändert aus dem Quelltext von WSJT-X (github.com/WSJTX/wsjtx, GPL v3, Ordner
! lib/jtty). Dieses Programm ist nur die Verbindung nach außen: Ton herein, Textzeilen heraus.
!
! Aufruf:
!   dxm_jtty tx "TEXT"
!        TEXT höchstens 80 Zeichen und 16 Rahmen. Ausgabe:
!          SENT text       so, wie er auf der Gegenseite erscheint (Großschrift, Unbekanntes als #)
!          FRAMES n
!          TONES 59*n Töne (0–3), 31,25 Baud, Tonabstand 31,25 Hz
!        oder  FEHLER  (Rückgabewert 2), wenn der Text nicht passt
!   dxm_jtty rx
!        läuft, bis die Eingabe endet. Eingabe (binär, 32-Bit-Zahlen, kleines Ende zuerst):
!          n > 0   es folgen n Abtastwerte (16 Bit, 12000 Hz)
!          -1      es folgen vier Zahlen: unterste Hz, oberste Hz, Rx-Frequenz, Toleranz
!          0       Ende
!        je Neuigkeit eine Zeile  U|Nummer|Stand|Hz|dB|Beginn s|Text
!          Stand 0 = wächst noch, 1 = vollständig, 2 = abgelaufen, 3 = Empfang beendet
program dxm_jtty
  implicit none
  character(len=8) :: was
  call get_command_argument(1, was)
  if (was == 'tx') then
     call senden()
  else if (was == 'rx') then
     call empfangen()
  else
     write(*,'(a)') 'Aufruf: dxm_jtty tx "TEXT"  oder  dxm_jtty rx'
     stop 1
  end if

contains

  subroutine senden()
    use jtty_mod, only: pack_jtty, unpack_jtty, MAX_FRAMES, JTTY_EXCHANGE_UNKNOWN
    interface
       subroutine genjtty_profile(umsg,exchange_profile,itone,nsym,frame_starts,is_final)
         use jtty_mod, only: MAX_FRAMES
         character(len=80), intent(inout) :: umsg
         integer, intent(in) :: exchange_profile
         integer, intent(out) :: itone(59*MAX_FRAMES),nsym
         integer, intent(out), optional :: frame_starts(MAX_FRAMES)
         integer, intent(in), optional :: is_final
       end subroutine genjtty_profile
    end interface
    character(len=200) :: roh
    character(len=80) :: text
    integer :: itone(59*MAX_FRAMES), nsym, laenge
    call get_command_argument(2, roh, laenge)
    nsym = 0
    if (laenge >= 1 .and. laenge <= 80) then
       text = roh(1:80)
       call genjtty_profile(text, JTTY_EXCHANGE_UNKNOWN, itone, nsym)
    end if
    if (nsym <= 0) then
       write(*,'(a)') 'FEHLER'
       stop 2
    end if
    write(*,'(a,a)') 'SENT ', trim(text)
    write(*,'(a,i0)') 'FRAMES ', nsym/59
    write(*,'(a,1x,*(i1,1x))') 'TONES', itone(1:nsym)
  end subroutine senden

  subroutine empfangen()
    use iso_c_binding
    use jtty_receive_context
    use jtty_filler, only: strip_filler_text
    interface
       integer(c_int) function dxm_lesen(ziel, bytes) bind(C, name='dxm_lesen')
         import :: c_int, c_ptr
         type(c_ptr), value :: ziel
         integer(c_int), value :: bytes
       end function dxm_lesen
    end interface
    integer, parameter :: NPUF = 40*12000
    integer(c_int16_t), allocatable, target :: puf(:)
    integer(c_int), target :: kopf, werte(4)
    integer(c_int) :: h, nfa, nfb, r
    integer(c_int64_t) :: erste, ende, noetig
    real(c_float) :: f0, ftol
    integer :: n, weg

    allocate(puf(NPUF))
    puf = 0
    nfa = 200; nfb = 2900; f0 = 1500.0; ftol = 50.0
    erste = 0; n = 0
    h = jtty_rx_create()
    call jtty_rx_begin(h, 1_c_int64_t, 0_c_int64_t, 0_c_int64_t, 384_c_int)
    write(*,'(a)') 'BEREIT'
    flush(6)
    do
       if (dxm_lesen(c_loc(kopf), 4_c_int) /= 4) exit
       if (kopf == -1) then
          if (dxm_lesen(c_loc(werte), 16_c_int) /= 16) exit
          nfa = werte(1); nfb = werte(2); f0 = real(werte(3)); ftol = real(werte(4))
          cycle
       end if
       if (kopf <= 0 .or. kopf > 12000) exit
       if (n + kopf > NPUF) then                     ! darf nicht vorkommen (es wird laufend aufgeräumt)
          write(*,'(a)') 'FEHLER Puffer'
          exit
       end if
       if (dxm_lesen(c_loc(puf(n+1)), 2*kopf) /= 2*kopf) exit
       n = n + kopf
       ende = erste + n
       r = jtty_rx_process(h, puf, int(n,c_int), erste, ende, 100_c_int, nfa, nfb, f0, ftol)
       call melden(h)
       noetig = jtty_rx_next_required_sample(h)
       weg = int(max(0_c_int64_t, min(noetig - erste, int(n,c_int64_t))))
       if (weg > 12000) then
          puf(1:n-weg) = puf(weg+1:n)
          n = n - weg
          erste = erste + weg
       end if
    end do
    if (n > 0) then
       r = jtty_rx_process_final(h, puf, int(n,c_int), erste, erste + n, 100_c_int, nfa, nfb, f0, ftol)
       call melden(h)
    end if
    call jtty_rx_end(h, 3_c_int)
    call melden(h)
    write(*,'(a)') 'ENDE'
  end subroutine empfangen

  subroutine melden(h)
    use iso_c_binding
    use jtty_receive_context
    use jtty_filler, only: strip_filler_text
    integer(c_int), intent(in) :: h
    integer, parameter :: K = 30
    character(kind=c_char) :: text(80*K)
    integer(c_int64_t) :: ids(K)
    real(c_float) :: fr(K)
    real(c_double) :: st(K), la(K)
    integer(c_int) :: term(K), snr(K), n
    character(len=80) :: t, s
    integer :: i, j, l
    do
       n = jtty_rx_take_updates(h, int(K,c_int), text, ids, fr, st, la, term, snr)
       if (n <= 0) exit
       do i = 1, n
          do j = 1, 80
             t(j:j) = text((i-1)*80+j)
          end do
          call strip_filler_text(t, s, l)
          write(*,'(a,i0,a,i0,a,f0.1,a,i0,a,f0.2,a,a)') 'U|', ids(i), '|', term(i), '|', fr(i), '|', snr(i), '|', st(i), '|', s(1:l)
       end do
       flush(6)
    end do
  end subroutine melden
end program dxm_jtty
