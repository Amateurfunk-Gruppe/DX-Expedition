! dxm_js8 – Empfang und Sendesignal für JS8 in DX Expedition.
!
! Decoder und Tonfolge stammen aus dem Quelltext von JS8Call (github.com/js8call/js8call, GPL v3, Ordner lib/js8*),
! der seinerseits auf dem FT8-Decoder von WSJT-X aufbaut. Zwei Stellen sind berichtigt (siehe bauen_js8.py):
! js8/subtractjs8.f90 legte sein Filter bei jedem Aufruf neu an, berechnete es aber nur beim ersten;
! js8/syncjs8.f90 verwarf bei kräftigen Signalen den richtigen Kandidaten zugunsten eines Scheinkandidaten
! auf der Nachbarfrequenz mit ganz anderem Zeitversatz.
!
! Aufruf:
!   dxm_js8 rx  M datei.wav [Tiefe 1-3] [FminHz] [FmaxHz]
!        je Dekodierung eine Zeile  0|snr|dt|df|0|0|guete|RAHMEN i3   (RAHMEN = 12 Zeichen, i3 = Rahmenart 0-7)
!        am Schluss  ENDE
!   dxm_js8 tx  M RAHMEN i3 f0_Hz ausgabe.f32
!        Ausgabe: SENT RAHMEN i3, TONES 79 ..., SAMPLES n; Datei mit float32 bei 48 kHz (Amplitude 1)
!   M: A = Normal (15 s), B = Schnell (10 s), C = Turbo (6 s), E = Langsam (30 s)
module dxm_js8_sammler
  use js8a_decode
  use js8b_decode
  use js8c_decode
  use js8e_decode
  implicit none
  integer, parameter :: NMERK = 300
  integer :: ntreffer = 0
  character(len=37) :: texte(NMERK)
  integer :: snrs(NMERK)
  real :: dts(NMERK), freqs(NMERK), gueten(NMERK)
contains
  subroutine merken(snr,dt,freq,decoded,qual)
    integer, intent(in) :: snr
    real, intent(in) :: dt, freq, qual
    character(len=37), intent(in) :: decoded
    integer :: i
    do i = 1, ntreffer                      ! dieselbe Sendung nur einmal (spätere Durchgänge finden sie erneut)
       if (texte(i) == decoded .and. abs(freqs(i) - freq) < 6.0) then
          if (snr > snrs(i)) snrs(i) = snr
          return
       end if
    end do
    if (ntreffer < NMERK) then
       ntreffer = ntreffer + 1
       texte(ntreffer) = decoded
       snrs(ntreffer) = snr
       dts(ntreffer) = dt
       freqs(ntreffer) = freq
       gueten(ntreffer) = qual
    end if
  end subroutine merken

  subroutine cb_a(this,snr,dt,freq,decoded,nap,qual)
    class(js8a_decoder), intent(inout) :: this
    integer, intent(in) :: snr
    real, intent(in) :: dt
    real, intent(in) :: freq
    character(len=37), intent(in) :: decoded
    integer, intent(in) :: nap
    real, intent(in) :: qual
    call merken(snr,dt,freq,decoded,qual)
  end subroutine cb_a

  subroutine cb_b(this,snr,dt,freq,decoded,nap,qual)
    class(js8b_decoder), intent(inout) :: this
    integer, intent(in) :: snr
    real, intent(in) :: dt
    real, intent(in) :: freq
    character(len=37), intent(in) :: decoded
    integer, intent(in) :: nap
    real, intent(in) :: qual
    call merken(snr,dt,freq,decoded,qual)
  end subroutine cb_b

  subroutine cb_c(this,snr,dt,freq,decoded,nap,qual)
    class(js8c_decoder), intent(inout) :: this
    integer, intent(in) :: snr
    real, intent(in) :: dt
    real, intent(in) :: freq
    character(len=37), intent(in) :: decoded
    integer, intent(in) :: nap
    real, intent(in) :: qual
    call merken(snr,dt,freq,decoded,qual)
  end subroutine cb_c

  subroutine cb_e(this,snr,dt,freq,decoded,nap,qual)
    class(js8e_decoder), intent(inout) :: this
    integer, intent(in) :: snr
    real, intent(in) :: dt
    real, intent(in) :: freq
    character(len=37), intent(in) :: decoded
    integer, intent(in) :: nap
    real, intent(in) :: qual
    call merken(snr,dt,freq,decoded,qual)
  end subroutine cb_e
end module dxm_js8_sammler

program dxm_js8
  use dxm_js8_sammler
  implicit none
  integer, parameter :: NGROSS = 30*12000
  integer*2, allocatable :: iwave(:)
  real, allocatable :: wave(:)
  type(js8a_decoder) :: da
  type(js8b_decoder) :: db
  type(js8c_decoder) :: dc
  type(js8e_decoder) :: de
  character(len=512) :: arg, datei, fout
  character(len=1) :: m
  character(len=22) :: msg, msgsent
  character(len=68) :: alphabet
  character(len=4) :: kennung
  integer*1 :: msgbits(87)
  integer :: itone(79)
  integer :: tiefe, nfa, nfb, i, j, k, ios, i3bit, nsps, icos, nwave, nsym, pos, laenge, nlesen, nrampe
  integer(kind=4) :: n4
  integer(kind=2) :: kanaele, bits
  real :: f0, spacing, twopi, r
  real(kind=8) :: phi, dphi
  logical :: newdat, gefunden

  alphabet = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-+/?.'
  twopi = 8.0*atan(1.0)
  if (command_argument_count() < 3) then
     write(*,'(a)') 'Aufruf: dxm_js8 rx M datei.wav [Tiefe] [Fmin] [Fmax]  |  dxm_js8 tx M RAHMEN i3 f0 ausgabe.f32'
     stop 2
  end if
  call get_command_argument(1, arg)
  call get_command_argument(2, m)
  select case (m)
  case ('A'); nsps = 1920; icos = 1
  case ('B'); nsps = 1200; icos = 2
  case ('C'); nsps = 600;  icos = 2
  case ('E'); nsps = 3840; icos = 2
  case default
     write(*,'(a)') 'FEHLER unbekannte Geschwindigkeit '//m
     stop 1
  end select

  if (trim(arg) == 'rx') then
     call get_command_argument(3, datei)
     tiefe = 2; nfa = 200; nfb = 3000
     if (command_argument_count() >= 4) then; call get_command_argument(4, arg); read(arg,*,iostat=ios) tiefe; end if
     if (command_argument_count() >= 5) then; call get_command_argument(5, arg); read(arg,*,iostat=ios) nfa; end if
     if (command_argument_count() >= 6) then; call get_command_argument(6, arg); read(arg,*,iostat=ios) nfb; end if
     tiefe = max(1, min(3, tiefe))
     allocate(iwave(NGROSS))
     iwave = 0
     ! WAV lesen: Abschnitt „data“ suchen, 16 Bit, ein Kanal
     open(10, file=trim(datei), access='stream', form='unformatted', status='old', iostat=ios)
     if (ios /= 0) then
        write(*,'(a)') 'FEHLER Aufnahme nicht lesbar'
        stop 1
     end if
     pos = 13
     gefunden = .false.
     kanaele = 1; bits = 16
     do
        read(10, pos=pos, iostat=ios) kennung, n4
        if (ios /= 0) exit
        laenge = n4
        if (kennung == 'fmt ') then
           read(10, pos=pos+10, iostat=ios) kanaele
           read(10, pos=pos+22, iostat=ios) bits
        else if (kennung == 'data') then
           gefunden = .true.
           exit
        end if
        pos = pos + 8 + laenge + mod(laenge, 2)
     end do
     if (.not. gefunden .or. bits /= 16 .or. kanaele /= 1) then
        write(*,'(a)') 'FEHLER Aufnahme hat nicht das Format 16 Bit, ein Kanal'
        stop 1
     end if
     nlesen = min(NGROSS, max(0, laenge/2))
     if (nlesen > 0) read(10, pos=pos+8, iostat=ios) iwave(1:nlesen)
     close(10)
     ntreffer = 0
     newdat = .true.
     select case (m)
     case ('A'); call da%decode(cb_a, iwave, 1500, newdat, 0, nfa, nfb, tiefe, .false., 75, .false.)
     case ('B'); call db%decode(cb_b, iwave, 1500, newdat, 0, nfa, nfb, tiefe, .false., 75, .false.)
     case ('C'); call dc%decode(cb_c, iwave, 1500, newdat, 0, nfa, nfb, tiefe, .false., 75, .false.)
     case ('E'); call de%decode(cb_e, iwave, 1500, newdat, 0, nfa, nfb, tiefe, .false., 75, .false.)
     end select
     do i = 1, ntreffer
        write(*,'("0|",i0,"|",f0.2,"|",i0,"|0|0|",f4.2,"|",a12," ",a1)') snrs(i), dts(i), nint(freqs(i)), &
             max(0.0, min(1.0, gueten(i))), texte(i)(1:12), texte(i)(22:22)
     end do
     write(*,'(a)') 'ENDE'

  else if (trim(arg) == 'tx') then
     if (command_argument_count() < 6) then
        write(*,'(a)') 'FEHLER zu wenige Angaben'
        stop 1
     end if
     call get_command_argument(3, arg); msg = arg(1:12)
     do i = 1, 12
        if (index(alphabet, msg(i:i)) == 0 .or. msg(i:i) == ' ') then
           write(*,'(a)') 'FEHLER Rahmen braucht 12 Zeichen aus dem JS8-Alphabet'
           stop 1
        end if
     end do
     call get_command_argument(4, arg); read(arg,*,iostat=ios) i3bit
     if (ios /= 0 .or. i3bit < 0 .or. i3bit > 7) then
        write(*,'(a)') 'FEHLER Rahmenart 0 bis 7'
        stop 1
     end if
     call get_command_argument(5, arg); read(arg,*,iostat=ios) f0
     call get_command_argument(6, fout)
     call genjs8(msg, icos, i3bit, msgsent, msgbits, itone)
     nsym = 79
     nwave = nsym*nsps*4                      ! 48 kHz
     spacing = 12000.0/nsps
     allocate(wave(nwave))
     phi = 0.d0
     k = 0
     do i = 1, nsym
        dphi = dble(twopi)*(dble(f0) + itone(i)*dble(spacing))/48000.d0
        do j = 1, nsps*4
           k = k + 1
           phi = phi + dphi
           if (phi > dble(twopi)) phi = phi - dble(twopi)
           wave(k) = sin(real(phi))
        end do
     end do
     nrampe = 48*5                            ! 5 ms weich ein- und ausblenden (kein Knacken)
     do i = 1, nrampe
        r = 0.5*(1.0 - cos(twopi*0.5*real(i-1)/real(nrampe)))
        wave(i) = wave(i)*r
        wave(nwave-i+1) = wave(nwave-i+1)*r
     end do
     write(*,'(a,a12,1x,i1)') 'SENT ', msg(1:12), i3bit
     write(*,'(a,i4,79i2)') 'TONES ', nsym, itone
     write(*,'(a,i9)') 'SAMPLES ', nwave
     open(11, file=trim(fout), access='stream', form='unformatted', status='replace', iostat=ios)
     if (ios /= 0) then
        write(*,'(a)') 'FEHLER Ausgabedatei nicht schreibbar'
        stop 1
     end if
     write(11) wave
     close(11)
  else
     write(*,'(a)') 'FEHLER unbekannter Aufruf'
     stop 1
  end if
end program dxm_js8
